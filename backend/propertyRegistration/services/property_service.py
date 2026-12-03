from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from audit import service as audit
from chain.attestations import try_attest
from chain.types import ChainRevert, RegistryStatus, property_key, to_bytes32
from core.errors import ApiError, bad_request, conflict, forbidden
from liens.models import Caveat, CaveatStatus, Lien, LienStatus
from propertyRegistration.core.exceptions import (
    PropertyAlreadyExistsError,
    PropertyNotFoundError,
    UnauthorizedRegistrationError,
    WalletNotVerifiedError,
)
from propertyRegistration.models.property import BlockchainStatus, Property, RegistrationStatus
from propertyRegistration.repositories.property_repository import PropertyRepository
from propertyRegistration.schemas.property import PropertyRegistrationRequest
from propertyRegistration.services.blockchain.blockchain_interface import TransactionStatus
from propertyRegistration.services.geo import check_boundary
from propertyRegistration.utils.metadata_hash import build_property_metadata, metadata_sha256
from propertyRegistration.utils.wallet import WalletVerificationService, validate_wallet_address

FINAL_STATUSES = {
    RegistrationStatus.VERIFIED.value,
    RegistrationStatus.REJECTED.value,
    RegistrationStatus.TOKENIZED.value,
    RegistrationStatus.FROZEN.value,
    RegistrationStatus.REVOKED.value,
}


class PropertyService:
    def __init__(self, db: AsyncSession, blockchain, wallet_verifier: WalletVerificationService):
        self.repository = PropertyRepository(db)
        self.db = db
        self.blockchain = blockchain  # chain client (MockChain / Web3Chain)
        self.wallet_verifier = wallet_verifier

    @staticmethod
    def _make_property_id(user_id: str, survey_number: str) -> str:
        import hashlib

        suffix = hashlib.sha256(f"{user_id}:{survey_number}".encode()).hexdigest()[:16]
        return f"PROP-{suffix.upper()}"

    @staticmethod
    def _metadata(record, property_id: str) -> dict:
        return build_property_metadata(record, property_id)

    # ------------------------------------------------------------------ registration

    async def register_property(self, user, data: PropertyRegistrationRequest) -> Property:
        if not user.wallet_address:
            raise UnauthorizedRegistrationError("Authenticated user has no associated wallet")
        owner_wallet = validate_wallet_address(user.wallet_address)
        if not await self.wallet_verifier.verify_wallet_ownership(
            user.user_id,
            owner_wallet,
            wallet_verified=getattr(user, "wallet_verified", False),
            signature=data.wallet_signature,
            message=data.signature_message,
        ):
            raise WalletNotVerifiedError("Wallet ownership could not be verified")

        property_id = self._make_property_id(user.user_id, data.survey_number)
        existing = await self.repository.get_by_property_id(property_id)
        if existing and existing.registration_status != RegistrationStatus.RECONCILIATION_REQUIRED.value and existing.registration_status != RegistrationStatus.FAILED.value and existing.registration_status != RegistrationStatus.PENDING_BLOCKCHAIN.value:
            raise PropertyAlreadyExistsError("Property already registered")

        geo = None
        if data.boundary_geojson:
            geo = await check_boundary(self.db, data.boundary_geojson, declared_area_sqft=data.area, exclude_property_id=property_id)

        meta_source = data.model_dump()
        meta_source["ulpin"] = data.ulpin.upper() if data.ulpin else None
        meta_source["boundary_hash"] = geo.boundary_hash if geo else None
        metadata_hash = metadata_sha256(self._metadata(meta_source, property_id))
        blockchain_property_id = property_key(property_id)

        if existing:
            record = existing
            record.metadata_hash = metadata_hash
            record.owner_wallet = owner_wallet
            record.registration_status = RegistrationStatus.PENDING_BLOCKCHAIN.value
        else:
            record = Property(
                title=data.title,
                ownership_type=data.ownership_type,
                registration_date=data.registration_date,
                government_registration_ref=data.government_registration_ref,
                valuation_in_inr=data.valuation_in_inr,
                property_id=property_id,
                owner_user_id=user.user_id,
                owner_wallet=owner_wallet,
                survey_number=data.survey_number,
                property_type=data.property_type,
                address=data.address,
                city=data.city,
                district=data.district,
                state=data.state,
                pin_code=data.pin_code,
                area=data.area,
                land_type=data.land_type,
                latitude=data.latitude,
                longitude=data.longitude,
                metadata_hash=metadata_hash,
                blockchain_property_id=blockchain_property_id,
                registration_status=RegistrationStatus.PENDING_BLOCKCHAIN.value,
                blockchain_status=BlockchainStatus.NOT_SUBMITTED.value,
            )
            await self.repository.create(record)
        if data.ulpin:
            record.ulpin = data.ulpin.upper()
            record.ulpin_history = [{"ulpin": record.ulpin, "since": datetime.now(timezone.utc).date().isoformat(), "reason": "registration"}]
        if geo:
            record.boundary = func.ST_SetSRID(func.ST_GeomFromGeoJSON(geo.canonical), 4326)
            record.boundary_geojson = geo.geojson
            record.boundary_hash = geo.boundary_hash
            record.computed_area_sqm = geo.computed_area_sqm
            record.geo_flags = geo.flags or None
        audit.record(self.db, "PROPERTY_REGISTERED", actor=user, property_id=record.id, entity_type="property", entity_id=property_id,
                     details={"survey_number": data.survey_number, "geo_flags": [f["type"] for f in (geo.flags if geo else [])]})
        await self.db.commit()
        await self.db.refresh(record)

        try:
            if data.tx_hash:
                result = await self.blockchain.verify_transaction_receipt(data.tx_hash, property_id, owner_wallet, metadata_hash)
            else:
                chain_record = await self.blockchain.get_property(property_id)
                if chain_record.exists:
                    record.blockchain_status = BlockchainStatus.CONFIRMED.value
                    record.registration_status = RegistrationStatus.REGISTERED.value
                    await self.db.commit()
                    await self.db.refresh(record)
                    return record
                result = await self.blockchain.register_property(property_id, owner_wallet, metadata_hash)
        except Exception:
            record.registration_status = RegistrationStatus.RECONCILIATION_REQUIRED.value
            record.blockchain_status = BlockchainStatus.FAILED.value
            await self.db.commit()
            raise

        self._apply_registration_result(record, result)
        await self.db.commit()
        await self.db.refresh(record)
        return record

    @staticmethod
    def _apply_registration_result(record: Property, result) -> None:
        record.transaction_hash = result.transaction_hash
        record.block_number = result.block_number
        record.contract_address = result.contract_address
        record.network_chain_id = result.chain_id
        record.blockchain_status = result.status.value
        if result.status == TransactionStatus.CONFIRMED:
            record.registration_status = RegistrationStatus.REGISTERED.value
        elif result.status == TransactionStatus.CONFIRMATION_TIMEOUT:
            record.registration_status = RegistrationStatus.RECONCILIATION_REQUIRED.value
        else:
            record.registration_status = RegistrationStatus.FAILED.value

    async def confirm_transaction(self, record_id: UUID, tx_hash: str, user) -> Property:
        record = await self.get_property(record_id, user)
        if record.owner_user_id != user.user_id and user.role != "admin":
            raise UnauthorizedRegistrationError("Not authorized to confirm this property transaction")
        result = await self.blockchain.verify_transaction_receipt(tx_hash, record.property_id, record.owner_wallet, record.metadata_hash)
        self._apply_registration_result(record, result)
        await self.db.commit()
        await self.db.refresh(record)
        return record

    # ------------------------------------------------------------------ reads

    async def get_property(self, record_id: UUID, user=None) -> Property:
        record = await self.repository.get_by_id(record_id)
        if not record:
            raise PropertyNotFoundError("Property not found")
        return record

    async def encumbrance_summary(self, record: Property) -> dict:
        liens = await self.db.scalar(
            select(func.count()).select_from(Lien).where(Lien.property_id == record.id, Lien.status == LienStatus.ACTIVE.value)
        )
        caveats = await self.db.scalar(
            select(func.count()).select_from(Caveat).where(Caveat.property_id == record.id, Caveat.status == CaveatStatus.OPEN.value)
        )
        status = "DISPUTED" if caveats else ("ENCUMBERED" if liens else "CLEAR")
        return {"status": status, "active_liens": int(liens or 0), "open_caveats": int(caveats or 0)}

    async def with_encumbrance(self, record: Property) -> Property:
        """Loads documents and attaches the encumbrance summary for API responses."""
        await self.db.refresh(record, attribute_names=["documents"])
        record.encumbrance = await self.encumbrance_summary(record)
        return record

    async def list_properties(self, user, page: int = 1, page_size: int = 20, mine: bool = False, status: str | None = None,
                              search: str | None = None, listed: bool | None = None):
        owner_id = user.user_id if mine else None
        return await self.repository.list_properties(page=page, page_size=page_size, owner_user_id=owner_id, status=status, search=search, listed=listed)

    async def get_blockchain_details(self, record_id: UUID, user):
        record = await self.get_property(record_id, user)
        chain_record = await self.blockchain.get_property(record.property_id)
        return record, chain_record

    async def verify_property(self, record_id: UUID, user):
        record = await self.get_property(record_id, user)
        database_hash = metadata_sha256(self._metadata(record, record.property_id))
        chain = await self.blockchain.get_property(record.property_id)
        verified = (
            database_hash.lower() == record.metadata_hash.lower()
            and chain.exists
            and chain.metadata_hash.lower() == database_hash.lower()
        )
        return database_hash, chain.metadata_hash if chain.exists else None, verified

    # ------------------------------------------------------------------ officer adjudication

    async def adjudicate_property(self, record_id: UUID, user, *, approve: bool, note_or_reason: str | None = None,
                                  wallet_signature: str | None = None, signature_message: str | None = None) -> Property:
        if not user.wallet_address:
            raise UnauthorizedRegistrationError("Officer account has no associated wallet")
        officer_wallet = validate_wallet_address(user.wallet_address)
        await self.wallet_verifier.verify_wallet_ownership(
            user.user_id, officer_wallet, wallet_verified=getattr(user, "wallet_verified", False),
            signature=wallet_signature, message=signature_message,
        )

        record = await self.get_property(record_id, user)
        if record.registration_status in FINAL_STATUSES:
            raise PropertyAlreadyExistsError(f"Property has already been finalized as {record.registration_status}")

        chain_status = await self.blockchain.property_status(record.property_id)
        if approve:
            if chain_status == RegistryStatus.NONE:
                raise conflict("Property must be anchored on-chain before officer approval")
            notes = (note_or_reason or "Approved by cadastral officer").strip()
            if chain_status == RegistryStatus.REGISTERED:
                tx = await self.blockchain.set_property_status(record.property_id, RegistryStatus.VERIFIED)
                record.verify_tx_hash = tx.tx_hash
            record.registration_status = RegistrationStatus.VERIFIED.value
            record.review_notes = notes
            record.attestation_uid = await try_attest(
                self.blockchain, "PropertyVerified",
                [to_bytes32(record.blockchain_property_id), to_bytes32(record.metadata_hash), notes[:200]],
                record.owner_wallet,
            )
        else:
            reason = (note_or_reason or "").strip()
            if not reason:
                raise bad_request("A rejection reason is required")
            if chain_status == RegistryStatus.REGISTERED:
                tx = await self.blockchain.set_property_status(record.property_id, RegistryStatus.REVOKED)
                record.verify_tx_hash = tx.tx_hash
            record.registration_status = RegistrationStatus.REJECTED.value
            record.review_notes = reason

        record.reviewed_by_user_id = str(user.user_id)
        record.reviewed_by_wallet = officer_wallet
        record.reviewed_at = datetime.now(timezone.utc)
        audit.record(self.db, "PROPERTY_APPROVED" if approve else "PROPERTY_REJECTED", actor=user, property_id=record.id,
                     entity_type="property", entity_id=record.property_id, tx_hash=record.verify_tx_hash,
                     details={"notes": record.review_notes, "attestation_uid": record.attestation_uid})
        await self.db.commit()
        await self.db.refresh(record)
        return record

    # ------------------------------------------------------------------ marketplace listing

    async def set_listing(self, record_id: UUID, user, price_wei: int, price_inr: Decimal | None) -> Property:
        record = await self.get_property(record_id, user)
        if record.owner_user_id != user.user_id and user.role != "admin":
            raise forbidden("Only the current owner can list this property")
        if record.registration_status != RegistrationStatus.TOKENIZED.value:
            raise conflict("Only tokenized properties (verified title NFT minted) can be listed")
        if await self.blockchain.is_encumbered(record.property_id):
            raise conflict("Property is encumbered (active lien or open caveat) and cannot be listed")
        record.is_listed = True
        record.listing_price_wei = int(price_wei)
        record.listing_price_inr = price_inr
        record.listed_at = datetime.now(timezone.utc)
        audit.record(self.db, "PROPERTY_LISTED", actor=user, property_id=record.id, entity_type="property", entity_id=record.property_id,
                     details={"price_wei": str(price_wei), "price_inr": str(price_inr) if price_inr else None})
        await self.db.commit()
        await self.db.refresh(record)
        return record

    async def clear_listing(self, record_id: UUID, user) -> Property:
        record = await self.get_property(record_id, user)
        if record.owner_user_id != user.user_id and user.role != "admin":
            raise forbidden("Only the current owner can unlist this property")
        record.is_listed = False
        record.listed_at = None
        audit.record(self.db, "PROPERTY_UNLISTED", actor=user, property_id=record.id, entity_type="property", entity_id=record.property_id)
        await self.db.commit()
        await self.db.refresh(record)
        return record

    # ------------------------------------------------------------------ admin reconciliation

    async def resync_from_chain(self, record_id: UUID, user) -> Property:
        """Admin action: make the DB owner/status agree with the on-chain registry."""
        from authentication.models.models import User

        record = await self.get_property(record_id, user)
        owner = await self.blockchain.property_owner(record.property_id)
        status = await self.blockchain.property_status(record.property_id)
        if owner is None:
            raise ApiError(409, "Property is not registered on-chain")
        if owner != record.owner_wallet:
            record.owner_wallet = owner
            new_owner = await self.db.scalar(select(User).where(func.lower(User.wallet_address) == owner.lower()))
            record.owner_user_id = str(new_owner.id) if new_owner else f"wallet:{owner}"
        status_map = {RegistryStatus.FROZEN: RegistrationStatus.FROZEN.value, RegistryStatus.REVOKED: RegistrationStatus.REVOKED.value}
        if status in status_map:
            record.registration_status = status_map[status]
        elif status == RegistryStatus.VERIFIED and record.registration_status in {RegistrationStatus.FROZEN.value, RegistrationStatus.REGISTERED.value}:
            record.registration_status = RegistrationStatus.TOKENIZED.value if record.token_id else RegistrationStatus.VERIFIED.value
        audit.record(self.db, "PROPERTY_RESYNCED", actor=user, property_id=record.id, entity_type="property", entity_id=record.property_id,
                     details={"owner": owner, "chain_status": status.name})
        await self.db.commit()
        await self.db.refresh(record)
        return record
