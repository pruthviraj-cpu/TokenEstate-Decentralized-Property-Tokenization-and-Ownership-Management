"""Phase 1/2/8: per-property documents - forensic intake, officer review, on-chain
anchoring in DocumentRegistry, and EAS forensic attestations."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from audit import service as audit
from authentication.models.models import User
from authentication.services.dependencies import INSTITUTIONAL_ROLES
from chain.attestations import try_attest
from chain.types import DocType, RegistryStatus, to_bytes32
from core.errors import ApiError, bad_request, conflict, forbidden, not_found
from core.settings import get_settings
from documentVerification.services.crypto_hash import compute_keccak256
from documentVerification.services.pipeline import pin_json, run_pipeline, validate_pdf_upload
from propertyRegistration.models.document import DocumentStatus, PropertyDocument
from propertyRegistration.models.property import Property, RegistrationStatus
from propertyRegistration.utils.wallet import WalletVerificationService, validate_wallet_address

CLOSED_PROPERTY_STATUSES = {RegistrationStatus.REJECTED.value, RegistrationStatus.REVOKED.value}


class DocumentService:
    def __init__(self, db: AsyncSession, chain, wallet_verifier: WalletVerificationService):
        self.db = db
        self.chain = chain
        self.wallet_verifier = wallet_verifier

    async def _property(self, property_id: UUID) -> Property:
        record = await self.db.get(Property, property_id)
        if not record:
            raise not_found("Property")
        return record

    async def get(self, property_id: UUID, document_id: UUID) -> PropertyDocument:
        doc = await self.db.get(PropertyDocument, document_id)
        if not doc or doc.property_id != property_id:
            raise not_found("Document")
        return doc

    async def list(self, property_id: UUID) -> list[PropertyDocument]:
        await self._property(property_id)
        rows = await self.db.scalars(
            select(PropertyDocument).where(PropertyDocument.property_id == property_id).order_by(PropertyDocument.created_at)
        )
        return list(rows)

    async def _owner_name(self, record: Property) -> str | None:
        if not str(record.owner_user_id).isdigit():
            return None
        owner = await self.db.get(User, int(record.owner_user_id))
        return owner.full_name if owner else None

    # ------------------------------------------------------------------ intake

    async def upload(self, property_id: UUID, user, file_bytes: bytes, filename: str, doc_type: str) -> PropertyDocument:
        doc_type = (doc_type or "").strip().upper()
        if doc_type not in DocType.__members__:
            raise bad_request(f"Unknown doc_type '{doc_type}'. Use one of: {', '.join(DocType.__members__)}")
        validate_pdf_upload(filename, file_bytes)
        record = await self._property(property_id)
        if record.owner_user_id != user.user_id and user.role not in INSTITUTIONAL_ROLES:
            raise forbidden("Only the property owner or an officer can attach documents to this property")
        if record.registration_status in CLOSED_PROPERTY_STATUSES:
            raise conflict(f"Cannot attach documents to a {record.registration_status} property")

        file_hash = compute_keccak256(file_bytes)
        duplicate = await self.db.scalar(
            select(PropertyDocument).where(PropertyDocument.property_id == property_id, PropertyDocument.keccak256_hash == file_hash)
        )
        if duplicate:
            raise conflict("This exact file has already been attached to the property")

        result = await run_pipeline(
            file_bytes, filename,
            survey_number=record.survey_number,
            owner_name=await self._owner_name(record),
            pin=True,
            pin_metadata={"propertyId": record.property_id, "docType": doc_type},
        )
        doc = PropertyDocument(
            property_id=record.id,
            doc_type=doc_type,
            file_name=filename[:255],
            file_size=len(file_bytes),
            keccak256_hash=result.keccak256_hash,
            content_keccak256_hash=result.content_keccak256_hash,
            sha256_hash=result.sha256_hash,
            ipfs_cid=result.ipfs_cid,
            is_mock_cid=result.is_mock_cid,
            risk_score=result.risk_score,
            fraud_report=result.report(),
            status=DocumentStatus.PENDING_REVIEW.value if result.is_authentic else DocumentStatus.FRAUD_DETECTED.value,
            uploaded_by_user_id=user.user_id,
        )
        self.db.add(doc)
        await self.db.flush()
        audit.record(self.db, "DOCUMENT_UPLOADED" if result.is_authentic else "DOCUMENT_FRAUD_DETECTED", actor=user,
                     property_id=record.id, entity_type="document", entity_id=doc.id,
                     details={"doc_type": doc_type, "risk_score": result.risk_score, "flags": result.flags[:10]})
        await self.db.commit()
        await self.db.refresh(doc)
        return doc

    # ------------------------------------------------------------------ officer review

    async def _officer_wallet(self, user, signature: str | None, message: str | None) -> str:
        if not user.wallet_address:
            raise bad_request("Officer account has no verified wallet")
        wallet = validate_wallet_address(user.wallet_address)
        await self.wallet_verifier.verify_wallet_ownership(
            user.user_id, wallet, wallet_verified=user.wallet_verified, signature=signature, message=message
        )
        return wallet

    async def approve(self, property_id: UUID, document_id: UUID, user, *, notes: str | None, signature: str | None, message: str | None) -> PropertyDocument:
        wallet = await self._officer_wallet(user, signature, message)
        record = await self._property(property_id)
        doc = await self.get(property_id, document_id)
        if doc.status != DocumentStatus.PENDING_REVIEW.value:
            raise conflict(f"Only PENDING_REVIEW documents can be approved (current: {doc.status})")
        if await self.chain.property_status(record.property_id) == RegistryStatus.NONE:
            raise conflict("The property must be registered on-chain before its documents can be anchored")
        if doc.is_mock_cid and get_settings().is_production:
            raise conflict("Document has a mock IPFS CID; configure PINATA_JWT and re-upload before anchoring")

        tx = await self.chain.anchor_document(record.property_id, doc.keccak256_hash, doc.content_keccak256_hash, int(DocType[doc.doc_type]), doc.ipfs_cid or "")
        doc.anchored_tx_hash = tx.tx_hash
        doc.anchored_block = tx.block_number
        doc.status = DocumentStatus.VERIFIED.value
        doc.reviewed_by_user_id = user.user_id
        doc.reviewed_by_wallet = wallet
        doc.review_notes = (notes or "Verified by officer").strip()
        doc.reviewed_at = datetime.now(timezone.utc)
        doc.report_cid = await pin_json(
            {"property_id": record.property_id, "document": str(doc.id), "file_keccak256": doc.keccak256_hash,
             "content_keccak256": doc.content_keccak256_hash, "fraud_report": doc.fraud_report},
            f"forensic-report-{doc.id}",
        )
        doc.attestation_uid = await try_attest(
            self.chain, "DocumentForensics",
            [to_bytes32(record.blockchain_property_id), to_bytes32(doc.keccak256_hash), to_bytes32(doc.content_keccak256_hash),
             int(doc.risk_score), doc.report_cid or ""],
            record.owner_wallet,
        )
        audit.record(self.db, "DOCUMENT_VERIFIED", actor=user, property_id=record.id, entity_type="document", entity_id=doc.id,
                     tx_hash=tx.tx_hash, details={"doc_type": doc.doc_type, "attestation_uid": doc.attestation_uid})
        await self.db.commit()
        await self.db.refresh(doc)
        return doc

    async def reject(self, property_id: UUID, document_id: UUID, user, *, reason: str | None, signature: str | None, message: str | None) -> PropertyDocument:
        await self._officer_wallet(user, signature, message)
        doc = await self.get(property_id, document_id)
        if doc.status not in {DocumentStatus.PENDING_REVIEW.value, DocumentStatus.FRAUD_DETECTED.value}:
            raise conflict(f"Document cannot be rejected from status {doc.status}")
        if not (reason or "").strip():
            raise bad_request("A rejection reason is required")
        doc.status = DocumentStatus.REJECTED.value
        doc.reviewed_by_user_id = user.user_id
        doc.reviewed_by_wallet = user.wallet_address
        doc.review_notes = reason.strip()
        doc.reviewed_at = datetime.now(timezone.utc)
        audit.record(self.db, "DOCUMENT_REJECTED", actor=user, property_id=property_id, entity_type="document", entity_id=doc.id, details={"reason": doc.review_notes})
        await self.db.commit()
        await self.db.refresh(doc)
        return doc

    async def revoke(self, property_id: UUID, document_id: UUID, user, *, reason: str | None, signature: str | None, message: str | None) -> PropertyDocument:
        await self._officer_wallet(user, signature, message)
        record = await self._property(property_id)
        doc = await self.get(property_id, document_id)
        if doc.status != DocumentStatus.VERIFIED.value:
            raise conflict("Only VERIFIED (anchored) documents can be revoked")
        if not (reason or "").strip():
            raise bad_request("A revocation reason is required")
        tx = await self.chain.revoke_document(record.property_id, doc.keccak256_hash, reason.strip())
        doc.status = DocumentStatus.REVOKED.value
        doc.review_notes = reason.strip()
        doc.reviewed_at = datetime.now(timezone.utc)
        audit.record(self.db, "DOCUMENT_REVOKED", actor=user, property_id=record.id, entity_type="document", entity_id=doc.id, tx_hash=tx.tx_hash, details={"reason": reason})
        await self.db.commit()
        await self.db.refresh(doc)
        return doc


class TokenizationService:
    """Phase 2: mint the 1:1 locked title NFT for a verified parcel."""

    def __init__(self, db: AsyncSession, chain, wallet_verifier: WalletVerificationService):
        self.db = db
        self.chain = chain
        self.wallet_verifier = wallet_verifier

    async def preflight(self, record: Property) -> dict:
        settings = get_settings()
        docs = list(await self.db.scalars(select(PropertyDocument).where(PropertyDocument.property_id == record.id)))
        anchored = {d.doc_type for d in docs if d.status == DocumentStatus.VERIFIED.value and d.anchored_tx_hash}
        required = settings.required_doc_type_list
        checks = [
            {"key": "verified", "label": "Property verified by an officer", "ok": record.registration_status in {RegistrationStatus.VERIFIED.value, RegistrationStatus.TOKENIZED.value}},
            *[{"key": f"doc:{t}", "label": f"{t.replace('_', ' ').title()} anchored on-chain", "ok": t in anchored} for t in required],
            {"key": "not_tokenized", "label": "Title not yet minted", "ok": not record.token_id},
        ]
        return {"ready": all(c["ok"] for c in checks), "checks": checks, "required_doc_types": required}

    async def tokenize(self, record_id: UUID, user, *, signature: str | None = None, message: str | None = None) -> dict:
        record = await self.db.get(Property, record_id)
        if not record:
            raise not_found("Property")
        if user.role != "admin":
            if record.owner_user_id != user.user_id:
                raise forbidden("Only the registered owner can tokenize this property")
            if not user.wallet_address or validate_wallet_address(user.wallet_address) != record.owner_wallet:
                raise forbidden("Your verified wallet does not match the property's owner wallet")
            await self.wallet_verifier.verify_wallet_ownership(user.user_id, user.wallet_address, wallet_verified=user.wallet_verified, signature=signature, message=message)
        if record.token_id or record.registration_status == RegistrationStatus.TOKENIZED.value:
            raise conflict("Property title has already been tokenized")
        pre = await self.preflight(record)
        if not pre["ready"]:
            missing = [c["label"] for c in pre["checks"] if not c["ok"]]
            raise ApiError(409, "Tokenization preconditions not met: " + "; ".join(missing))
        if not await self.chain.documents_complete(record.property_id):
            raise conflict("DocumentRegistry reports required documents are incomplete on-chain")

        settings = get_settings()
        docs = [d for d in await self.db.scalars(select(PropertyDocument).where(PropertyDocument.property_id == record.id)) if d.status == DocumentStatus.VERIFIED.value]
        metadata = {
            "name": f"{record.title} - Title {record.property_id}",
            "description": "Verifiable, non-transferable (ERC-5192) title record of a registered land parcel on TokenEstate. "
            "Legal ownership remains subject to applicable law and government records.",
            "external_url": f"{settings.public_app_url.rstrip('/')}/verify/{record.id}",
            "attributes": [
                {"trait_type": "Property ID", "value": record.property_id},
                {"trait_type": "Survey Number", "value": record.survey_number},
                {"trait_type": "District", "value": record.district},
                {"trait_type": "State", "value": record.state},
                {"trait_type": "Property Type", "value": record.property_type},
                {"trait_type": "Land Type", "value": record.land_type},
                {"trait_type": "Area (sq ft)", "value": float(record.area)},
                {"trait_type": "Metadata Hash", "value": record.metadata_hash},
                *([{"trait_type": "ULPIN", "value": record.ulpin}] if record.ulpin else []),
                *([{"trait_type": "Boundary Hash", "value": record.boundary_hash}] if record.boundary_hash else []),
            ],
            "properties": {
                "registry_property_id": record.blockchain_property_id,
                "documents": [{"type": d.doc_type, "cid": d.ipfs_cid, "content_keccak256": d.content_keccak256_hash, "file_keccak256": d.keccak256_hash} for d in docs],
            },
        }
        metadata_cid = await pin_json(metadata, f"title-{record.property_id}")
        token_uri = f"ipfs://{metadata_cid}"
        tx = await self.chain.mint_title(record.property_id, token_uri)
        from chain.types import token_id_for

        token_id = str(tx.return_value if tx.return_value is not None else token_id_for(record.property_id))
        record.token_id = token_id
        record.token_contract = tx.contract_address
        record.mint_tx_hash = tx.tx_hash
        record.token_uri = token_uri
        record.tokenized_at = datetime.now(timezone.utc)
        record.registration_status = RegistrationStatus.TOKENIZED.value
        audit.record(self.db, "NFT_MINTED", actor=user, property_id=record.id, entity_type="property", entity_id=record.property_id,
                     tx_hash=tx.tx_hash, details={"token_id": token_id, "token_uri": token_uri})
        await self.db.commit()
        return {"token_id": token_id, "tx_hash": tx.tx_hash, "contract_address": tx.contract_address or "", "block_number": tx.block_number,
                "token_uri": token_uri, "metadata_cid": metadata_cid}
