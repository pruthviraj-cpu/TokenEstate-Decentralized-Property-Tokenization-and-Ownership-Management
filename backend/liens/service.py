"""Phase 7: liens (mortgages) and caveats (disputes) recorded on LienRegistry.

Lenders register/release liens on their own loans; any verified user may file a caveat;
officers resolve caveats (upheld => the registry revokes the parcel). The relayer holds
RECORDER/OFFICER roles on-chain; authorization is enforced here by role + ownership.
"""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from web3 import Web3

from audit import service as audit
from authentication.services.dependencies import INSTITUTIONAL_ROLES
from chain.attestations import try_attest
from chain.types import to_bytes32
from core.errors import bad_request, conflict, forbidden, not_found
from liens.models import Caveat, CaveatStatus, Lien, LienStatus
from propertyRegistration.models.property import Property, RegistrationStatus

ENCUMBERABLE = {RegistrationStatus.VERIFIED.value, RegistrationStatus.TOKENIZED.value, RegistrationStatus.FROZEN.value}
CAVEATABLE = ENCUMBERABLE | {RegistrationStatus.REGISTERED.value}


def _verified_wallet(user) -> str:
    if not user.wallet_address or not user.wallet_verified:
        raise forbidden("A verified wallet is required")
    return Web3.to_checksum_address(user.wallet_address)


class LienService:
    def __init__(self, db: AsyncSession, chain):
        self.db = db
        self.chain = chain

    async def _property(self, property_id: UUID) -> Property:
        prop = await self.db.get(Property, property_id)
        if not prop:
            raise not_found("Property")
        return prop

    async def _refresh_status(self, prop: Property) -> None:
        """Mirror the registry's auto-freeze/unfreeze/revoke into the DB row."""
        from chain.types import RegistryStatus

        status = await self.chain.property_status(prop.property_id)
        if status == RegistryStatus.FROZEN:
            prop.registration_status = RegistrationStatus.FROZEN.value
            prop.is_listed = False
        elif status == RegistryStatus.REVOKED:
            prop.registration_status = RegistrationStatus.REVOKED.value
            prop.is_listed = False
        elif status == RegistryStatus.VERIFIED and prop.registration_status == RegistrationStatus.FROZEN.value:
            prop.registration_status = RegistrationStatus.TOKENIZED.value if prop.token_id else RegistrationStatus.VERIFIED.value

    # ------------------------------------------------------------------ liens

    async def register_lien(self, user, data) -> Lien:
        lender = _verified_wallet(user)
        prop = await self._property(data.property_id)
        if prop.registration_status not in ENCUMBERABLE:
            raise conflict(f"Liens can only be recorded on verified parcels (status: {prop.registration_status})")
        ref_hash = Web3.to_hex(Web3.keccak(text=f"{prop.property_id}:{data.loan_reference}"))
        dup = await self.db.scalar(select(Lien).where(Lien.reference_hash == ref_hash, Lien.status == LienStatus.ACTIVE.value))
        if dup:
            raise conflict("An active lien with this loan reference already exists")
        result = await self.chain.register_lien(prop.property_id, lender, ref_hash, data.document_cid or "")
        lien = Lien(
            lien_id=int(result.return_value), property_id=prop.id, lender_user_id=user.user_id, lender_wallet=lender,
            lender_name=data.lender_name or user.full_name or user.username, loan_reference=data.loan_reference,
            reference_hash=ref_hash, amount_inr=data.amount_inr, document_cid=data.document_cid,
            status=LienStatus.ACTIVE.value, register_tx=result.tx_hash,
        )
        self.db.add(lien)
        await self._refresh_status(prop)
        await self.db.flush()
        audit.record(self.db, "LIEN_REGISTERED", actor=user, property_id=prop.id, entity_type="lien", entity_id=lien.id, tx_hash=result.tx_hash,
                     details={"lien_id": lien.lien_id, "loan_reference": data.loan_reference})
        await self.db.commit()
        await self.db.refresh(lien)
        return lien

    async def release_lien(self, lien_uuid: UUID, user) -> Lien:
        lien = await self.db.get(Lien, lien_uuid)
        if not lien:
            raise not_found("Lien")
        if lien.status != LienStatus.ACTIVE.value:
            raise conflict("Lien is already released")
        is_lender = (user.wallet_address or "").lower() == lien.lender_wallet.lower()
        if not (is_lender or user.role in {"admin", "officer"}):
            raise forbidden("Only the lender (or an officer) can release this lien")
        prop = await self._property(lien.property_id)
        result = await self.chain.release_lien(lien.lien_id)
        lien.status = LienStatus.RELEASED.value
        lien.release_tx = result.tx_hash
        lien.released_at = datetime.now(timezone.utc)
        lien.attestation_uid = await try_attest(
            self.chain, "LienReleased", [to_bytes32(prop.blockchain_property_id), int(lien.lien_id)], prop.owner_wallet
        )
        await self._refresh_status(prop)
        audit.record(self.db, "LIEN_RELEASED", actor=user, property_id=prop.id, entity_type="lien", entity_id=lien.id, tx_hash=result.tx_hash,
                     details={"lien_id": lien.lien_id, "attestation_uid": lien.attestation_uid})
        await self.db.commit()
        await self.db.refresh(lien)
        return lien

    # ------------------------------------------------------------------ caveats

    async def file_caveat(self, user, data) -> Caveat:
        filer = _verified_wallet(user)
        prop = await self._property(data.property_id)
        if prop.registration_status not in CAVEATABLE:
            raise conflict(f"Caveats cannot be filed on a parcel in status {prop.registration_status}")
        if prop.blockchain_status != "CONFIRMED":
            raise conflict("The parcel is not yet confirmed on-chain")
        result = await self.chain.file_caveat(prop.property_id, filer, data.evidence_cid or "")
        cav = Caveat(caveat_id=int(result.return_value), property_id=prop.id, filer_user_id=user.user_id, filer_wallet=filer,
                     reason=data.reason, evidence_cid=data.evidence_cid, status=CaveatStatus.OPEN.value, file_tx=result.tx_hash)
        self.db.add(cav)
        await self._refresh_status(prop)
        await self.db.flush()
        audit.record(self.db, "CAVEAT_FILED", actor=user, property_id=prop.id, entity_type="caveat", entity_id=cav.id, tx_hash=result.tx_hash,
                     details={"caveat_id": cav.caveat_id})
        await self.db.commit()
        await self.db.refresh(cav)
        return cav

    async def resolve_caveat(self, caveat_uuid: UUID, user, data) -> Caveat:
        cav = await self.db.get(Caveat, caveat_uuid)
        if not cav:
            raise not_found("Caveat")
        if cav.status != CaveatStatus.OPEN.value:
            raise conflict("Caveat is already resolved")
        prop = await self._property(cav.property_id)
        result = await self.chain.resolve_caveat(cav.caveat_id, data.upheld)
        cav.status = CaveatStatus.UPHELD.value if data.upheld else CaveatStatus.DISMISSED.value
        cav.resolve_tx = result.tx_hash
        cav.resolved_by_user_id = user.user_id
        cav.resolution_notes = data.notes
        cav.resolved_at = datetime.now(timezone.utc)
        await self._refresh_status(prop)
        audit.record(self.db, "CAVEAT_RESOLVED", actor=user, property_id=prop.id, entity_type="caveat", entity_id=cav.id, tx_hash=result.tx_hash,
                     details={"caveat_id": cav.caveat_id, "upheld": data.upheld})
        await self.db.commit()
        await self.db.refresh(cav)
        return cav

    # ------------------------------------------------------------------ reads

    async def list_liens(self, user, property_id: UUID | None, mine: bool) -> list[Lien]:
        stmt = select(Lien).order_by(Lien.created_at.desc())
        if property_id:
            stmt = stmt.where(Lien.property_id == property_id)
        if mine or (user.role not in INSTITUTIONAL_ROLES | {"auditor"} and not property_id):
            stmt = stmt.where(Lien.lender_user_id == user.user_id)
        return list(await self.db.scalars(stmt.limit(500)))

    async def list_caveats(self, user, property_id: UUID | None, status: str | None) -> list[Caveat]:
        stmt = select(Caveat).order_by(Caveat.created_at.desc())
        if property_id:
            stmt = stmt.where(Caveat.property_id == property_id)
        elif user.role not in INSTITUTIONAL_ROLES | {"auditor"}:
            stmt = stmt.where(Caveat.filer_user_id == user.user_id)
        if status:
            stmt = stmt.where(Caveat.status == status.upper())
        return list(await self.db.scalars(stmt.limit(500)))

    async def encumbrance(self, property_id: UUID) -> dict:
        prop = await self._property(property_id)
        liens = list(await self.db.scalars(select(Lien).where(Lien.property_id == prop.id).order_by(Lien.created_at.desc())))
        caveats = list(await self.db.scalars(select(Caveat).where(Caveat.property_id == prop.id).order_by(Caveat.created_at.desc())))
        open_cav = any(c.status == CaveatStatus.OPEN.value for c in caveats)
        active = any(lien.status == LienStatus.ACTIVE.value for lien in liens)
        try:
            on_chain = await self.chain.is_encumbered(prop.property_id)
        except Exception:
            on_chain = None
        return {"property_id": prop.id, "status": "DISPUTED" if open_cav else ("ENCUMBERED" if active else "CLEAR"),
                "on_chain_encumbered": on_chain, "liens": liens, "caveats": caveats}


def ensure_reason(reason: str) -> str:
    if not reason.strip():
        raise bad_request("A reason is required")
    return reason.strip()
