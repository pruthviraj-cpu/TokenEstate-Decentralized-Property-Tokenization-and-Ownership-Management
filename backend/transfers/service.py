"""Phase 3: escrow-backed property transfers."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from audit import service as audit
from authentication.models.models import User
from authentication.services.dependencies import INSTITUTIONAL_ROLES
from chain.attestations import try_attest
from chain.types import DealState, ChainEvent, to_bytes32
from core.errors import ApiError, bad_request, conflict, forbidden, not_found
from propertyRegistration.models.property import Property
from propertyRegistration.utils.wallet import WalletVerificationService, validate_wallet_address
from transfers.models import OPEN_STATES, Transfer, TransferState

READ_ALL_ROLES = INSTITUTIONAL_ROLES | {"auditor"}


async def user_id_for_wallet(db: AsyncSession, wallet: str) -> str | None:
    user = await db.scalar(select(User).where(func.lower(User.wallet_address) == wallet.lower()))
    return str(user.id) if user else None


async def apply_deal_state(db: AsyncSession, transfer: Transfer, state: TransferState, tx_hash: str | None) -> bool:
    """Idempotently move a transfer to `state` and apply side effects. Shared by the API
    and the chain indexer. Returns True if anything changed."""
    if transfer.state == state.value:
        return False
    if transfer.state not in OPEN_STATES:
        return False  # terminal states never move
    transfer.state = state.value
    if state == TransferState.ACCEPTED:
        transfer.accept_tx = transfer.accept_tx or tx_hash
    elif state == TransferState.APPROVED:
        transfer.approve_tx = transfer.approve_tx or tx_hash
    elif state == TransferState.COMPLETED:
        transfer.complete_tx = transfer.complete_tx or tx_hash
        prop = await db.get(Property, transfer.property_id)
        if prop is not None:
            prop.owner_wallet = transfer.buyer_wallet
            prop.owner_user_id = transfer.buyer_user_id or await user_id_for_wallet(db, transfer.buyer_wallet) or f"wallet:{transfer.buyer_wallet}"
            prop.is_listed = False
            prop.listed_at = None
            prop.listing_price_wei = None
    elif state in (TransferState.CANCELLED, TransferState.EXPIRED):
        transfer.cancel_tx = transfer.cancel_tx or tx_hash
    return True


class TransferService:
    def __init__(self, db: AsyncSession, chain, wallet_verifier: WalletVerificationService):
        self.db = db
        self.chain = chain
        self.wallet_verifier = wallet_verifier

    # ------------------------------------------------------------------ helpers

    def _wallet(self, user) -> str:
        if not user.wallet_address or not user.wallet_verified:
            raise forbidden("A verified wallet is required for escrow actions")
        return validate_wallet_address(user.wallet_address)

    async def _events(self, tx_hash: str, name: str) -> list[ChainEvent]:
        events = [e for e in await self.chain.get_receipt_events(tx_hash) if e.contract == "EscrowManager" and e.event == name]
        if not events:
            raise bad_request(f"Transaction {tx_hash} did not emit EscrowManager.{name}")
        return events

    async def get(self, transfer_id: UUID, user) -> Transfer:
        t = await self.db.get(Transfer, transfer_id)
        if not t:
            raise not_found("Transfer")
        wallet = (user.wallet_address or "").lower()
        if user.role not in READ_ALL_ROLES and wallet not in (t.buyer_wallet.lower(), t.seller_wallet.lower()):
            raise forbidden("You are not a party to this transfer")
        return t

    # ------------------------------------------------------------------ create / list

    async def create(self, user, property_id: UUID, tx_hash: str) -> Transfer:
        buyer = self._wallet(user)
        prop = await self.db.get(Property, property_id)
        if not prop:
            raise not_found("Property")
        offered = [e for e in await self._events(tx_hash, "DealOffered") if e.args["propertyId"].lower() == prop.blockchain_property_id.lower()]
        if not offered:
            raise bad_request("The offer transaction is for a different property")
        ev = offered[0]
        if ev.args["buyer"].lower() != buyer.lower():
            raise forbidden("The offer was not made from your verified wallet")
        deal_id = int(ev.args["dealId"])
        existing = await self.db.scalar(select(Transfer).where(Transfer.deal_id == deal_id))
        if existing:
            return existing
        seller = ev.args["seller"]
        transfer = Transfer(
            deal_id=deal_id,
            property_id=prop.id,
            buyer_user_id=user.user_id,
            seller_user_id=prop.owner_user_id if prop.owner_wallet.lower() == seller.lower() else await user_id_for_wallet(self.db, seller),
            buyer_wallet=buyer,
            seller_wallet=seller,
            price_wei=int(ev.args["price"]),
            fee_wei=int(ev.args["fee"]),
            price_inr=prop.listing_price_inr,
            state=TransferState.OFFERED.value,
            deadline=datetime.fromtimestamp(int(ev.args["deadline"]), tz=timezone.utc),
            offer_tx=tx_hash,
        )
        self.db.add(transfer)
        await self.db.flush()
        audit.record(self.db, "TRANSFER_OFFERED", actor=user, property_id=prop.id, entity_type="transfer", entity_id=transfer.id, tx_hash=tx_hash,
                     details={"deal_id": deal_id, "price_wei": str(transfer.price_wei)})
        await self.db.commit()
        await self.db.refresh(transfer)
        return transfer

    async def list(self, user, *, as_role: str | None, state: str | None, property_id: UUID | None) -> list[Transfer]:
        stmt = select(Transfer).order_by(Transfer.created_at.desc())
        wallet = (user.wallet_address or "").lower()
        if as_role == "buyer":
            stmt = stmt.where(func.lower(Transfer.buyer_wallet) == wallet)
        elif as_role == "seller":
            stmt = stmt.where(func.lower(Transfer.seller_wallet) == wallet)
        elif user.role not in READ_ALL_ROLES:
            stmt = stmt.where(or_(func.lower(Transfer.buyer_wallet) == wallet, func.lower(Transfer.seller_wallet) == wallet))
        if state:
            stmt = stmt.where(Transfer.state == state.upper())
        if property_id:
            stmt = stmt.where(Transfer.property_id == property_id)
        return list(await self.db.scalars(stmt.limit(500)))

    # ------------------------------------------------------------------ lifecycle

    async def accept(self, transfer_id: UUID, user, tx_hash: str | None) -> Transfer:
        t = await self.get(transfer_id, user)
        if self._wallet(user).lower() != t.seller_wallet.lower():
            raise forbidden("Only the seller can accept this offer")
        if not tx_hash:
            raise bad_request("tx_hash of the seller's EscrowManager.accept transaction is required")
        if not any(int(e.args["dealId"]) == t.deal_id for e in await self._events(tx_hash, "DealAccepted")):
            raise bad_request("The accept transaction is for a different deal")
        if t.state == TransferState.OFFERED.value:
            await apply_deal_state(self.db, t, TransferState.ACCEPTED, tx_hash)
            audit.record(self.db, "TRANSFER_ACCEPTED", actor=user, property_id=t.property_id, entity_type="transfer", entity_id=t.id, tx_hash=tx_hash)
            await self.db.commit()
            await self.db.refresh(t)
        return t

    async def approve(self, transfer_id: UUID, user, *, notes: str | None, signature: str | None, message: str | None) -> Transfer:
        t = await self.get(transfer_id, user)
        wallet = self._wallet(user)
        await self.wallet_verifier.verify_wallet_ownership(user.user_id, wallet, wallet_verified=True, signature=signature, message=message)
        if t.state != TransferState.ACCEPTED.value:
            raise conflict(f"Only ACCEPTED transfers can be approved (current: {t.state})")
        tx = await self.chain.approve_deal(t.deal_id)
        await apply_deal_state(self.db, t, TransferState.APPROVED, tx.tx_hash)
        t.officer_user_id = user.user_id
        t.officer_wallet = wallet
        t.officer_signature = signature
        t.notes = notes
        prop = await self.db.get(Property, t.property_id)
        t.attestation_uid = await try_attest(self.chain, "TransferApproved", [to_bytes32(prop.blockchain_property_id), int(t.deal_id)], t.buyer_wallet)
        audit.record(self.db, "TRANSFER_APPROVED", actor=user, property_id=t.property_id, entity_type="transfer", entity_id=t.id, tx_hash=tx.tx_hash,
                     details={"notes": notes, "attestation_uid": t.attestation_uid})
        await self.db.commit()
        await self.db.refresh(t)
        return t

    async def complete(self, transfer_id: UUID, user, tx_hash: str | None) -> Transfer:
        t = await self.get(transfer_id, user)
        if t.state == TransferState.COMPLETED.value:
            return t
        if t.state != TransferState.APPROVED.value:
            raise conflict(f"Only APPROVED transfers can be completed (current: {t.state})")
        if tx_hash:
            if not any(int(e.args["dealId"]) == t.deal_id for e in await self._events(tx_hash, "DealCompleted")):
                raise bad_request("The completion transaction is for a different deal")
        else:
            tx_hash = (await self.chain.complete_deal(t.deal_id)).tx_hash
        await apply_deal_state(self.db, t, TransferState.COMPLETED, tx_hash)
        audit.record(self.db, "TRANSFER_COMPLETED", actor=user, property_id=t.property_id, entity_type="transfer", entity_id=t.id, tx_hash=tx_hash,
                     details={"new_owner": t.buyer_wallet})
        await self.db.commit()
        await self.db.refresh(t)
        return t

    async def cancel(self, transfer_id: UUID, user, tx_hash: str | None, reason: str | None) -> Transfer:
        t = await self.get(transfer_id, user)
        if t.state not in OPEN_STATES:
            raise conflict(f"Transfer is already {t.state}")
        is_officer = user.role in INSTITUTIONAL_ROLES
        if tx_hash:
            if not any(int(e.args["dealId"]) == t.deal_id for e in await self._events(tx_hash, "DealCancelled")):
                raise bad_request("The cancel transaction is for a different deal")
        elif is_officer:
            tx_hash = (await self.chain.cancel_deal(t.deal_id)).tx_hash
        else:
            raise bad_request("Parties cancel from their own wallet: submit the EscrowManager.cancel tx_hash")
        await apply_deal_state(self.db, t, TransferState.CANCELLED, tx_hash)
        t.cancel_reason = reason
        audit.record(self.db, "TRANSFER_CANCELLED", actor=user, property_id=t.property_id, entity_type="transfer", entity_id=t.id, tx_hash=tx_hash,
                     details={"reason": reason})
        await self.db.commit()
        await self.db.refresh(t)
        return t

    async def expire(self, transfer_id: UUID, user) -> Transfer:
        t = await self.get(transfer_id, user)
        if t.state not in OPEN_STATES:
            raise conflict(f"Transfer is already {t.state}")
        tx = await self.chain.expire_deal(t.deal_id)
        await apply_deal_state(self.db, t, TransferState.EXPIRED, tx.tx_hash)
        audit.record(self.db, "TRANSFER_EXPIRED", actor=user, property_id=t.property_id, entity_type="transfer", entity_id=t.id, tx_hash=tx.tx_hash)
        await self.db.commit()
        await self.db.refresh(t)
        return t

    async def sync(self, transfer_id: UUID, user) -> Transfer:
        """Reconcile a transfer with the on-chain deal state."""
        t = await self.get(transfer_id, user)
        deal = await self.chain.get_deal(t.deal_id)
        if deal is None:
            raise ApiError(409, "Deal not found on-chain")
        if deal.state != DealState.NONE and deal.state.name != t.state:
            await apply_deal_state(self.db, t, TransferState(deal.state.name), None)
            await self.db.commit()
            await self.db.refresh(t)
        return t
