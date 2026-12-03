"""Phase 4: chain event indexer.

Polls contract logs in batches, waits for N confirmations, stores every event once in
`chain_events` (unique on chain_id/tx_hash/log_index) and runs idempotent handlers that
make PostgreSQL agree with the chain - the chain is the source of truth for ownership,
statuses, documents, deals and encumbrances.

Run it as its own process:  uv run python indexer_main.py
"""
import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from audit.models import ChainEventRecord, ChainSync
from chain.types import ChainEvent, RegistryStatus
from core.settings import Settings, get_settings
from liens.models import Caveat, CaveatStatus, Lien, LienStatus
from propertyRegistration.models.document import DocumentStatus, PropertyDocument
from propertyRegistration.models.property import Property, RegistrationStatus
from transfers.models import Transfer, TransferState
from transfers.service import apply_deal_state, user_id_for_wallet

log = logging.getLogger("tokenestate.indexer")

ACTOR_KEYS = ("by", "officer", "buyer", "seller", "lender", "filer", "owner", "account", "attester", "to")
DEAL_EVENTS = {
    "DealAccepted": TransferState.ACCEPTED,
    "DealApproved": TransferState.APPROVED,
    "DealCompleted": TransferState.COMPLETED,
    "DealCancelled": TransferState.CANCELLED,
    "DealLapsed": TransferState.EXPIRED,
}


def event_property_key(ev: ChainEvent) -> str | None:
    key = ev.args.get("propertyId")
    if key:
        return str(key).lower()
    if ev.contract == "PropertyTitleNFT" and "tokenId" in ev.args:
        return "0x" + format(int(ev.args["tokenId"]), "064x")
    return None


def event_actor(ev: ChainEvent) -> str | None:
    for k in ACTOR_KEYS:
        v = ev.args.get(k)
        if isinstance(v, str) and v.startswith("0x") and len(v) == 42:
            return v
    return None


class Indexer:
    def __init__(self, chain, session_factory: async_sessionmaker, settings: Settings | None = None):
        self.chain = chain
        self.session_factory = session_factory
        self.settings = settings or get_settings()
        self._rewound = False

    @property
    def start_block(self) -> int:
        return max(int(getattr(self.chain, "deploy_block", 0)) - 1, -1)

    async def status(self) -> dict:
        async with self.session_factory() as db:
            sync = await db.get(ChainSync, self.chain.chain_id)
            count = await db.scalar(select(func.count()).select_from(ChainEventRecord).where(ChainEventRecord.chain_id == self.chain.chain_id))
        return {"chain_id": self.chain.chain_id, "last_block": sync.last_block if sync else None, "events": int(count or 0),
                "head": await self.chain.latest_block()}

    async def run_once(self) -> int:
        """Process at most one batch. Returns the number of newly stored events."""
        latest = await self.chain.latest_block()
        head = latest - self.settings.effective_confirmations
        async with self.session_factory() as db:
            sync = await db.get(ChainSync, self.chain.chain_id)
            last = sync.last_block if sync else self.start_block
            if not self._rewound:
                last = max(self.start_block, last - self.settings.indexer_reorg_depth)
                self._rewound = True
            if head <= last:
                return 0
            to_block = min(head, last + self.settings.indexer_batch_blocks)
            events = await self.chain.get_events(last + 1, to_block)
            stored = 0
            for ev in sorted(events, key=lambda e: (e.block_number, e.log_index)):
                if await self._store(db, ev):
                    stored += 1
                    await self._handle(db, ev)
            if sync is None:
                db.add(ChainSync(chain_id=self.chain.chain_id, last_block=to_block))
            else:
                sync.last_block = to_block
            await db.commit()
            if stored:
                log.info("Indexed %d events in blocks %d-%d", stored, last + 1, to_block)
            return stored

    async def catch_up(self, max_batches: int = 1000) -> int:
        total = 0
        for _ in range(max_batches):
            latest = await self.chain.latest_block()
            n = await self.run_once()
            total += n
            async with self.session_factory() as db:
                sync = await db.get(ChainSync, self.chain.chain_id)
            if sync and sync.last_block >= latest - self.settings.effective_confirmations:
                break
        return total

    async def run_forever(self, stop: asyncio.Event | None = None) -> None:
        stop = stop or asyncio.Event()
        log.info("Indexer started for chain %s", self.chain.chain_id)
        while not stop.is_set():
            try:
                n = await self.run_once()
            except Exception as exc:  # keep running; RPC hiccups are expected
                log.exception("Indexer iteration failed: %s", exc)
                n = 0
            if n == 0:
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.settings.indexer_poll_seconds)
                except asyncio.TimeoutError:
                    pass

    # ------------------------------------------------------------------ storage

    async def _property_for(self, db: AsyncSession, key: str | None) -> Property | None:
        if not key:
            return None
        return await db.scalar(select(Property).where(func.lower(Property.blockchain_property_id) == key.lower()))

    async def _store(self, db: AsyncSession, ev: ChainEvent) -> bool:
        key = event_property_key(ev)
        prop = await self._property_for(db, key)
        stmt = (
            insert(ChainEventRecord)
            .values(
                chain_id=self.chain.chain_id,
                contract=ev.contract,
                event_name=ev.event,
                block_number=ev.block_number,
                block_time=datetime.fromtimestamp(ev.block_time, tz=timezone.utc) if ev.block_time else None,
                tx_hash=ev.tx_hash,
                log_index=ev.log_index,
                property_key=key,
                property_id=prop.id if prop else None,
                actor=event_actor(ev),
                args=ev.args,
            )
            .on_conflict_do_nothing(constraint="uq_chain_events_tx_log")
            .returning(ChainEventRecord.id)
        )
        return (await db.execute(stmt)).scalar_one_or_none() is not None

    # ------------------------------------------------------------------ handlers

    async def _handle(self, db: AsyncSession, ev: ChainEvent) -> None:
        handler = getattr(self, f"_on_{ev.event}", None)
        if handler is not None:
            await handler(db, ev)

    async def _on_PropertyRegistered(self, db, ev):
        prop = await self._property_for(db, event_property_key(ev))
        if prop and prop.registration_status in {RegistrationStatus.PENDING_BLOCKCHAIN.value, RegistrationStatus.RECONCILIATION_REQUIRED.value}:
            prop.registration_status = RegistrationStatus.REGISTERED.value
            prop.blockchain_status = "CONFIRMED"
            prop.transaction_hash = prop.transaction_hash or ev.tx_hash
            prop.block_number = prop.block_number or ev.block_number

    async def _on_PropertyStatusChanged(self, db, ev):
        prop = await self._property_for(db, event_property_key(ev))
        if not prop:
            return
        to = RegistryStatus(int(ev.args["to"]))
        current = prop.registration_status
        if to == RegistryStatus.FROZEN:
            prop.registration_status = RegistrationStatus.FROZEN.value
            prop.is_listed = False
        elif to == RegistryStatus.REVOKED and current != RegistrationStatus.REJECTED.value:
            prop.registration_status = RegistrationStatus.REVOKED.value
            prop.is_listed = False
        elif to == RegistryStatus.VERIFIED and current in {RegistrationStatus.FROZEN.value, RegistrationStatus.REGISTERED.value}:
            prop.registration_status = RegistrationStatus.TOKENIZED.value if prop.token_id else RegistrationStatus.VERIFIED.value

    async def _on_OwnershipUpdated(self, db, ev):
        prop = await self._property_for(db, event_property_key(ev))
        if not prop:
            return
        new_owner = ev.args["to"]
        if prop.owner_wallet.lower() != new_owner.lower():
            prop.owner_wallet = new_owner
            prop.owner_user_id = await user_id_for_wallet(db, new_owner) or f"wallet:{new_owner}"
        prop.is_listed = False
        prop.listing_price_wei = None

    async def _on_DocumentAnchored(self, db, ev):
        prop = await self._property_for(db, event_property_key(ev))
        if not prop:
            return
        doc = await db.scalar(
            select(PropertyDocument).where(PropertyDocument.property_id == prop.id, func.lower(PropertyDocument.keccak256_hash) == ev.args["fileHash"].lower())
        )
        if doc:
            doc.anchored_tx_hash = doc.anchored_tx_hash or ev.tx_hash
            doc.anchored_block = doc.anchored_block or ev.block_number
            if doc.status == DocumentStatus.PENDING_REVIEW.value:
                doc.status = DocumentStatus.VERIFIED.value

    async def _on_DocumentRevoked(self, db, ev):
        prop = await self._property_for(db, event_property_key(ev))
        if not prop:
            return
        doc = await db.scalar(
            select(PropertyDocument).where(PropertyDocument.property_id == prop.id, func.lower(PropertyDocument.keccak256_hash) == ev.args["fileHash"].lower())
        )
        if doc:
            doc.status = DocumentStatus.REVOKED.value

    async def _on_TitleMinted(self, db, ev):
        prop = await self._property_for(db, event_property_key(ev))
        if not prop:
            return
        prop.token_id = prop.token_id or str(int(ev.args["tokenId"]))
        prop.mint_tx_hash = prop.mint_tx_hash or ev.tx_hash
        prop.token_contract = prop.token_contract or ev.address
        prop.token_uri = prop.token_uri or ev.args.get("tokenURI")
        prop.tokenized_at = prop.tokenized_at or datetime.now(timezone.utc)
        if prop.registration_status == RegistrationStatus.VERIFIED.value:
            prop.registration_status = RegistrationStatus.TOKENIZED.value

    async def _on_DealOffered(self, db, ev):
        deal_id = int(ev.args["dealId"])
        if await db.scalar(select(Transfer).where(Transfer.deal_id == deal_id)):
            return
        prop = await self._property_for(db, event_property_key(ev))
        if not prop:
            return
        db.add(Transfer(
            deal_id=deal_id, property_id=prop.id,
            buyer_user_id=await user_id_for_wallet(db, ev.args["buyer"]),
            seller_user_id=await user_id_for_wallet(db, ev.args["seller"]),
            buyer_wallet=ev.args["buyer"], seller_wallet=ev.args["seller"],
            price_wei=int(ev.args["price"]), fee_wei=int(ev.args["fee"]), price_inr=prop.listing_price_inr,
            state=TransferState.OFFERED.value,
            deadline=datetime.fromtimestamp(int(ev.args["deadline"]), tz=timezone.utc), offer_tx=ev.tx_hash,
        ))
        await db.flush()

    async def _deal_event(self, db, ev):
        transfer = await db.scalar(select(Transfer).where(Transfer.deal_id == int(ev.args["dealId"])))
        if transfer:
            await apply_deal_state(db, transfer, DEAL_EVENTS[ev.event], ev.tx_hash)

    _on_DealAccepted = _deal_event
    _on_DealApproved = _deal_event
    _on_DealCompleted = _deal_event
    _on_DealCancelled = _deal_event
    _on_DealLapsed = _deal_event

    async def _on_LienRegistered(self, db, ev):
        lien_id = int(ev.args["lienId"])
        lien = await db.scalar(select(Lien).where(Lien.lien_id == lien_id))
        if lien:
            lien.register_tx = lien.register_tx or ev.tx_hash
            return
        prop = await self._property_for(db, event_property_key(ev))
        if prop:
            db.add(Lien(lien_id=lien_id, property_id=prop.id, lender_wallet=ev.args["lender"], lender_user_id=await user_id_for_wallet(db, ev.args["lender"]),
                        loan_reference="(registered directly on-chain)", reference_hash=ev.args["referenceHash"], document_cid=ev.args.get("cid") or None,
                        status=LienStatus.ACTIVE.value, register_tx=ev.tx_hash))
            await db.flush()

    async def _on_LienReleased(self, db, ev):
        lien = await db.scalar(select(Lien).where(Lien.lien_id == int(ev.args["lienId"])))
        if lien and lien.status != LienStatus.RELEASED.value:
            lien.status = LienStatus.RELEASED.value
            lien.release_tx = lien.release_tx or ev.tx_hash
            lien.released_at = lien.released_at or datetime.now(timezone.utc)

    async def _on_CaveatFiled(self, db, ev):
        caveat_id = int(ev.args["caveatId"])
        cav = await db.scalar(select(Caveat).where(Caveat.caveat_id == caveat_id))
        if cav:
            cav.file_tx = cav.file_tx or ev.tx_hash
            return
        prop = await self._property_for(db, event_property_key(ev))
        if prop:
            db.add(Caveat(caveat_id=caveat_id, property_id=prop.id, filer_wallet=ev.args["filer"], filer_user_id=await user_id_for_wallet(db, ev.args["filer"]),
                          reason="(filed directly on-chain)", evidence_cid=ev.args.get("cid") or None, status=CaveatStatus.OPEN.value, file_tx=ev.tx_hash))
            await db.flush()

    async def _on_CaveatResolved(self, db, ev):
        cav = await db.scalar(select(Caveat).where(Caveat.caveat_id == int(ev.args["caveatId"])))
        if cav and cav.status == CaveatStatus.OPEN.value:
            cav.status = CaveatStatus.UPHELD.value if ev.args["upheld"] else CaveatStatus.DISMISSED.value
            cav.resolve_tx = cav.resolve_tx or ev.tx_hash
            cav.resolved_at = cav.resolved_at or datetime.now(timezone.utc)


def property_uuid(value: str | UUID | None) -> UUID | None:
    if value is None or isinstance(value, UUID):
        return value
    return UUID(value)
