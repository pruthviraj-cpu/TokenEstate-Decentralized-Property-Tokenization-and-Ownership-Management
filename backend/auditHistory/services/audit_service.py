import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auditHistory.models.audit import AuditEventRecord, OwnershipHistoryRecord
from auditHistory.repositories.audit_repository import AuditRepository
from auditHistory.schemas.audit_schema import (
    AuditEventCreate,
    AuditEventResponse,
    AuditVerificationResponse,
    EventHashCheckResult,
    OwnershipRecordCreate,
    OwnershipRecordResponse,
    PropertyTimelineResponse,
    TransactionDetailResponse,
)
from propertyRegistration.models.property import Property
from propertyRegistration.services.blockchain.blockchain_interface import BlockchainService


class AuditHistoryService:
    def __init__(self, db: AsyncSession, blockchain: BlockchainService | None = None):
        self.db = db
        self.repo = AuditRepository(db)
        self.blockchain = blockchain

    @staticmethod
    def compute_event_hash(
        *,
        property_id: str,
        event_type: str,
        actor_address: str,
        role: str,
        details: str,
        tx_hash: str | None,
        block_number: int | None,
    ) -> str:
        payload = {
            "property_id": property_id,
            "event_type": event_type,
            "actor_address": actor_address.lower(),
            "role": role,
            "details": details,
            "tx_hash": (tx_hash or "").lower(),
            "block_number": block_number or 0,
        }
        canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True)
        return "0x" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _generate_event_code() -> str:
        return f"EVT-{uuid.uuid4().hex[:6].upper()}"

    @staticmethod
    def _serialize_event(record: AuditEventRecord) -> AuditEventResponse:
        logs: list[dict[str, Any]] = []
        if record.event_logs_json:
            try:
                parsed = json.loads(record.event_logs_json)
                if isinstance(parsed, list):
                    logs = parsed
            except json.JSONDecodeError:
                logs = []
        return AuditEventResponse(
            id=record.id,
            event_code=record.event_code,
            property_id=record.property_id,
            event_type=record.event_type,
            actor_address=record.actor_address,
            actor_user_id=record.actor_user_id,
            role=record.role,
            details=record.details,
            details_hash=record.details_hash,
            tx_hash=record.tx_hash,
            block_number=record.block_number,
            contract_address=record.contract_address,
            chain_id=record.chain_id,
            function_name=record.function_name,
            gas_used=record.gas_used,
            gas_fee_matic=record.gas_fee_matic,
            event_logs=logs,
            recorded_at=record.recorded_at,
        )

    @staticmethod
    def _check_chain_continuity(history: list[OwnershipHistoryRecord]) -> bool:
        if not history:
            return False
        if history[0].sequence_no != 1 or history[0].previous_owner_address is not None:
            return False
        for idx in range(1, len(history)):
            curr = history[idx]
            prev = history[idx - 1]
            if curr.sequence_no != idx + 1:
                return False
            if not curr.previous_owner_address:
                return False
            if curr.previous_owner_address.lower() != prev.owner_address.lower():
                return False
        return True

    async def _resolve_property(self, property_identifier: str) -> Property | None:
        # Support both human-readable property_id (PROP-...) and UUID string
        stmt = select(Property).where(Property.property_id == property_identifier)
        res = await self.db.execute(stmt)
        prop = res.scalar_one_or_none()
        if prop:
            return prop
        try:
            prop_uuid = uuid.UUID(property_identifier)
            res = await self.db.execute(select(Property).where(Property.id == prop_uuid))
            return res.scalar_one_or_none()
        except ValueError:
            return None

    async def sync_all_properties(self) -> None:
        """Backfill initial audit events and ownership records for registered properties."""
        result = await self.db.execute(select(Property))
        properties = list(result.scalars().all())
        for prop in properties:
            await self._ensure_property_seeded(prop)
        await self.db.commit()

    async def _ensure_property_seeded(self, prop: Property) -> None:
        existing_ownership = await self.repo.get_ownership_history(prop.property_id)
        if not existing_ownership:
            await self.repo.create_ownership_record(
                OwnershipHistoryRecord(
                    property_id=prop.property_id,
                    sequence_no=1,
                    owner_address=prop.owner_wallet,
                    previous_owner_address=None,
                    transfer_type="INITIAL_REGISTRATION",
                    deed_hash=prop.metadata_hash,
                    tx_hash=prop.transaction_hash,
                    block_number=prop.block_number or 0,
                    contract_address=prop.contract_address,
                    acquired_at=prop.created_at,
                )
            )

        existing_events = await self.repo.get_events_by_property(prop.property_id)
        if not existing_events:
            details = (
                f"Property '{prop.title}' (Survey {prop.survey_number}, {prop.city}) "
                f"registered on-chain with metadata hash {prop.metadata_hash}."
            )
            details_hash = self.compute_event_hash(
                property_id=prop.property_id,
                event_type="PropertyRegistered",
                actor_address=prop.owner_wallet,
                role="Owner",
                details=details,
                tx_hash=prop.transaction_hash,
                block_number=prop.block_number or 0,
            )
            event_logs = [
                {
                    "name": "PropertyRegistered",
                    "data": {
                        "propertyId": prop.property_id,
                        "owner": prop.owner_wallet,
                        "metadataHash": prop.metadata_hash,
                    },
                }
            ]
            await self.repo.create_event(
                AuditEventRecord(
                    event_code=self._generate_event_code(),
                    property_id=prop.property_id,
                    event_type="PropertyRegistered",
                    actor_address=prop.owner_wallet,
                    actor_user_id=prop.owner_user_id,
                    role="Owner",
                    details=details,
                    details_hash=details_hash,
                    tx_hash=prop.transaction_hash,
                    block_number=prop.block_number or 0,
                    contract_address=prop.contract_address,
                    chain_id=prop.network_chain_id or 80002,
                    function_name="registerProperty(bytes32 propertyId, address owner, bytes32 metadataHash)",
                    gas_used="112,400 units",
                    gas_fee_matic="0.00337 MATIC",
                    event_logs_json=json.dumps(event_logs),
                )
            )

    async def record_event(
        self, payload: AuditEventCreate, actor_user_id: str | None = None
    ) -> AuditEventResponse:
        prop = await self._resolve_property(payload.property_id)
        canonical_prop_id = prop.property_id if prop else payload.property_id

        details_hash = self.compute_event_hash(
            property_id=canonical_prop_id,
            event_type=payload.event_type,
            actor_address=payload.actor_address,
            role=payload.role,
            details=payload.details,
            tx_hash=payload.tx_hash,
            block_number=payload.block_number,
        )

        logs_json = (
            json.dumps(payload.event_logs)
            if payload.event_logs is not None
            else json.dumps(
                [
                    {
                        "name": payload.event_type,
                        "data": {
                            "propertyId": canonical_prop_id,
                            "actor": payload.actor_address,
                            "detailsHash": details_hash,
                        },
                    }
                ]
            )
        )

        record = AuditEventRecord(
            event_code=self._generate_event_code(),
            property_id=canonical_prop_id,
            event_type=payload.event_type,
            actor_address=payload.actor_address,
            actor_user_id=actor_user_id,
            role=payload.role,
            details=payload.details,
            details_hash=details_hash,
            tx_hash=payload.tx_hash,
            block_number=payload.block_number or 0,
            contract_address=payload.contract_address,
            chain_id=payload.chain_id or 80002,
            function_name=payload.function_name,
            gas_used=payload.gas_used,
            gas_fee_matic=payload.gas_fee_matic,
            event_logs_json=logs_json,
        )
        await self.repo.create_event(record)
        await self.db.commit()
        await self.db.refresh(record)
        return self._serialize_event(record)

    async def list_events(
        self,
        property_id: str | None = None,
        event_type: str | None = None,
        actor_address: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[AuditEventResponse], int]:
        await self.sync_all_properties()
        rows, total = await self.repo.list_events(
            property_id=property_id,
            event_type=event_type,
            actor_address=actor_address,
            search=search,
            page=page,
            page_size=page_size,
        )
        return [self._serialize_event(r) for r in rows], total

    async def get_ownership_history(
        self, property_identifier: str
    ) -> list[OwnershipRecordResponse]:
        prop = await self._resolve_property(property_identifier)
        canonical_id = prop.property_id if prop else property_identifier
        if prop:
            await self._ensure_property_seeded(prop)
            await self.db.commit()
        records = await self.repo.get_ownership_history(canonical_id)
        return [OwnershipRecordResponse.model_validate(r) for r in records]

    async def record_ownership_transition(
        self,
        property_identifier: str,
        payload: OwnershipRecordCreate,
        actor_user_id: str | None = None,
    ) -> OwnershipRecordResponse:
        prop = await self._resolve_property(property_identifier)
        canonical_id = prop.property_id if prop else property_identifier
        if prop:
            await self._ensure_property_seeded(prop)

        latest = await self.repo.get_latest_ownership(canonical_id)
        next_seq = (latest.sequence_no + 1) if latest else 1
        prev_owner = latest.owner_address if latest else None

        record = OwnershipHistoryRecord(
            property_id=canonical_id,
            sequence_no=next_seq,
            owner_address=payload.owner_address,
            previous_owner_address=prev_owner,
            owner_name=payload.owner_name,
            transfer_type=payload.transfer_type,
            deed_hash=payload.deed_hash,
            tx_hash=payload.tx_hash,
            block_number=payload.block_number or 0,
            contract_address=payload.contract_address,
            token_id=payload.token_id,
            agreed_price_inr=payload.agreed_price_inr,
            agreed_price_matic=payload.agreed_price_matic,
            verified_by=payload.verified_by,
        )
        await self.repo.create_ownership_record(record)

        # Keep Property current owner synchronized if it's a conveyance transfer
        if prop and prev_owner is not None:
            prop.owner_wallet = payload.owner_address

        event_type = (
            "NFTMinted"
            if payload.transfer_type.upper() == "MINTED_NFT"
            else "TransferCompleted"
            if prev_owner is not None
            else "PropertyRegistered"
        )
        details = (
            f"Ownership sequence #{next_seq} ({payload.transfer_type}) recorded: "
            f"{prev_owner or 'Genesis'} -> {payload.owner_address}."
        )
        details_hash = self.compute_event_hash(
            property_id=canonical_id,
            event_type=event_type,
            actor_address=payload.verified_by or payload.owner_address,
            role="Government Registrar" if payload.verified_by else "Participant",
            details=details,
            tx_hash=payload.tx_hash,
            block_number=payload.block_number or 0,
        )
        event_logs = [
            {
                "name": "OwnershipTransferred" if prev_owner else "OwnershipInitialized",
                "data": {
                    "propertyId": canonical_id,
                    "previousOwner": prev_owner,
                    "newOwner": payload.owner_address,
                    "sequenceNo": next_seq,
                    "transferType": payload.transfer_type,
                },
            }
        ]
        await self.repo.create_event(
            AuditEventRecord(
                event_code=self._generate_event_code(),
                property_id=canonical_id,
                event_type=event_type,
                actor_address=payload.verified_by or payload.owner_address,
                actor_user_id=actor_user_id,
                role="Government Registrar" if payload.verified_by else "Participant",
                details=details,
                details_hash=details_hash,
                tx_hash=payload.tx_hash,
                block_number=payload.block_number or 0,
                contract_address=payload.contract_address,
                function_name="recordOwnershipTransfer(bytes32 propertyId, address newOwner, string transferType)",
                gas_used="134,200 units",
                gas_fee_matic="0.00402 MATIC",
                event_logs_json=json.dumps(event_logs),
            )
        )

        await self.db.commit()
        await self.db.refresh(record)
        return OwnershipRecordResponse.model_validate(record)

    async def get_property_timeline(
        self, property_identifier: str
    ) -> PropertyTimelineResponse:
        prop = await self._resolve_property(property_identifier)
        canonical_id = prop.property_id if prop else property_identifier
        if prop:
            await self._ensure_property_seeded(prop)
            await self.db.commit()

        ownership = await self.repo.get_ownership_history(canonical_id)
        events = await self.repo.get_events_by_property(canonical_id)

        chain_valid = self._check_chain_continuity(ownership)
        current_owner = ownership[-1].owner_address if ownership else (prop.owner_wallet if prop else None)

        return PropertyTimelineResponse(
            property_id=canonical_id,
            current_owner_address=current_owner,
            ownership_count=len(ownership),
            event_count=len(events),
            chain_continuity_valid=chain_valid,
            ownership_history=[
                OwnershipRecordResponse.model_validate(r) for r in ownership
            ],
            events=[self._serialize_event(e) for e in events],
        )

    async def verify_property_audit_trail(
        self, property_identifier: str
    ) -> AuditVerificationResponse:
        prop = await self._resolve_property(property_identifier)
        canonical_id = prop.property_id if prop else property_identifier
        if prop:
            await self._ensure_property_seeded(prop)
            await self.db.commit()

        events = await self.repo.get_events_by_property(canonical_id)
        ownership = await self.repo.get_ownership_history(canonical_id)

        notes: list[str] = []
        event_checks: list[EventHashCheckResult] = []
        for evt in events:
            recomputed = self.compute_event_hash(
                property_id=evt.property_id,
                event_type=evt.event_type,
                actor_address=evt.actor_address,
                role=evt.role,
                details=evt.details,
                tx_hash=evt.tx_hash,
                block_number=evt.block_number,
            )
            matches = recomputed.lower() == evt.details_hash.lower()
            event_checks.append(
                EventHashCheckResult(
                    event_code=evt.event_code,
                    event_type=evt.event_type,
                    stored_hash=evt.details_hash,
                    recomputed_hash=recomputed,
                    matches=matches,
                )
            )

        event_hashes_valid = len(event_checks) > 0 and all(c.matches for c in event_checks)
        if not event_checks:
            notes.append("No audit events found for this property.")
        elif not event_hashes_valid:
            notes.append("Tamper alert: one or more audit event hashes failed recomputation.")
        else:
            notes.append(f"All {len(event_checks)} audit event hashes verified without tampering.")

        ownership_chain_valid = self._check_chain_continuity(ownership)
        if not ownership:
            notes.append("No ownership history records found.")
        elif not ownership_chain_valid:
            notes.append("Ownership continuity broken: previous owner link mismatch detected.")
        else:
            notes.append(f"Ownership provenance chain intact across {len(ownership)} record(s).")

        recorded_current_owner = ownership[-1].owner_address if ownership else None
        on_chain_owner: str | None = None
        on_chain_owner_matches: bool | None = None

        if self.blockchain is not None:
            try:
                chain_prop = await self.blockchain.get_property(canonical_id)
                if chain_prop.exists:
                    on_chain_owner = chain_prop.owner
                    if recorded_current_owner:
                        on_chain_owner_matches = (
                            chain_prop.owner.lower() == recorded_current_owner.lower()
                        )
                        if on_chain_owner_matches:
                            notes.append("Current owner wallet matches on-chain registry state.")
                        else:
                            notes.append("On-chain owner differs from recorded ownership timeline.")
                else:
                    notes.append("Property not found on configured blockchain node (local/mock state).")
            except Exception as exc:
                notes.append(f"Blockchain cross-check skipped: {exc}")

        verified = (
            event_hashes_valid
            and ownership_chain_valid
            and (on_chain_owner_matches is not False)
        )

        return AuditVerificationResponse(
            property_id=canonical_id,
            verified=verified,
            status="VERIFIED" if verified else "VERIFICATION_FAILED",
            event_count=len(events),
            ownership_count=len(ownership),
            event_hashes_valid=event_hashes_valid,
            ownership_chain_valid=ownership_chain_valid,
            on_chain_owner_matches=on_chain_owner_matches,
            on_chain_owner=on_chain_owner,
            recorded_current_owner=recorded_current_owner,
            checked_at=datetime.now(timezone.utc),
            event_checks=event_checks,
            notes=notes,
        )

    async def list_transactions(self, limit: int = 50) -> list[TransactionDetailResponse]:
        await self.sync_all_properties()
        records = await self.repo.list_transactions(limit=limit)
        seen: set[str] = set()
        results: list[TransactionDetailResponse] = []
        for rec in records:
            if not rec.tx_hash or rec.tx_hash.lower() in seen:
                continue
            seen.add(rec.tx_hash.lower())
            tx = await self.get_transaction_by_hash(rec.tx_hash)
            if tx:
                results.append(tx)
        return results

    async def get_transaction_by_hash(
        self, tx_hash: str
    ) -> TransactionDetailResponse | None:
        events = await self.repo.get_events_by_tx_hash(tx_hash)
        if events:
            primary = events[0]
            all_logs: list[dict[str, Any]] = []
            for evt in events:
                if evt.event_logs_json:
                    try:
                        parsed = json.loads(evt.event_logs_json)
                        if isinstance(parsed, list):
                            all_logs.extend(parsed)
                    except json.JSONDecodeError:
                        pass
            return TransactionDetailResponse(
                hash=primary.tx_hash or tx_hash,
                block_number=primary.block_number or 0,
                timestamp=primary.recorded_at,
                status="confirmed",
                from_address=primary.actor_address,
                to_address=primary.contract_address or "0x3F95C401fD1865c37E175bB88e6C503e19E923a1",
                contract_address=primary.contract_address or "0x3F95C401fD1865c37E175bB88e6C503e19E923a1",
                gas_used=primary.gas_used or "118,450 units",
                gas_fee_matic=primary.gas_fee_matic or "0.00355 MATIC",
                network=f"Polygon Amoy Testnet ({primary.chain_id or 80002})",
                function_name=primary.function_name or f"{primary.event_type}()",
                property_id=primary.property_id,
                event_logs=all_logs,
            )

        # Fallback: check Property table directly
        res = await self.db.execute(
            select(Property).where(Property.transaction_hash == tx_hash)
        )
        prop = res.scalar_one_or_none()
        if prop:
            return TransactionDetailResponse(
                hash=prop.transaction_hash or tx_hash,
                block_number=prop.block_number or 0,
                timestamp=prop.created_at,
                status="confirmed",
                from_address=prop.owner_wallet,
                to_address=prop.contract_address or "0x3F95C401fD1865c37E175bB88e6C503e19E923a1",
                contract_address=prop.contract_address or "0x3F95C401fD1865c37E175bB88e6C503e19E923a1",
                gas_used="112,400 units",
                gas_fee_matic="0.00337 MATIC",
                network=f"Polygon Amoy Testnet ({prop.network_chain_id or 80002})",
                function_name="registerProperty(bytes32 propertyId, address owner, bytes32 metadataHash)",
                property_id=prop.property_id,
                event_logs=[
                    {
                        "name": "PropertyRegistered",
                        "data": {
                            "propertyId": prop.property_id,
                            "owner": prop.owner_wallet,
                            "metadataHash": prop.metadata_hash,
                        },
                    }
                ],
            )
        return None
