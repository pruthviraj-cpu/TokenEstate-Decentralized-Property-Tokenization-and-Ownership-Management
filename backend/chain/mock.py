"""In-memory chain that mirrors the Solidity contracts' rules, errors and events.

Used when BLOCKCHAIN_SERVICE=mock and in the test-suite. One process-wide instance
(see chain.get_chain) so state survives across requests.
"""
import hashlib
import itertools
import time
from dataclasses import dataclass, field

from eth_abi import encode as abi_encode
from web3 import Web3

from chain.attestations import SCHEMA_TYPES, schema_uid
from chain.types import (
    ZERO_ADDRESS,
    CaveatState,
    ChainEvent,
    ChainRevert,
    DealState,
    DealView,
    RegistryStatus,
    TxDetails,
    TxResult,
    property_key,
)
from core.settings import get_settings
from propertyRegistration.core.exceptions import BlockchainTransactionError, BlockchainVerificationError
from propertyRegistration.services.blockchain.blockchain_interface import (
    BlockchainProperty,
    BlockchainRegistrationResult,
    TransactionStatus,
)

RELAYER = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
ADDRESSES = {
    "PropertyRegistry": "0x5FbDB2315678afecb367f032d93F642f64180aa3",
    "DocumentRegistry": "0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512",
    "PropertyTitleNFT": "0x9fE46736679d2D9a65F0992F2272dE9f3c7fa6e0",
    "EscrowManager": "0xCf7Ed3AccA5a467e9e704C703E8D87F634fB0Fc9",
    "LienRegistry": "0xDc64a140Aa3E981100a9becA4E685f962f0cF6C9",
    "EAS": "0x959922bE3CAee4b8Cd9a407cc3ac1C251C2007B1",
}
REQUIRED_MASK_DEFAULT = (1 << 0) | (1 << 1)


def _cs(addr: str) -> str:
    return Web3.to_checksum_address(addr)


@dataclass
class _Parcel:
    owner: str
    metadata_hash: str
    registered_at: int
    status: RegistryStatus = RegistryStatus.REGISTERED


@dataclass
class _Doc:
    content_hash: str
    doc_type: int
    cid: str
    revoked: bool = False


@dataclass
class _Deal:
    key: str
    buyer: str
    seller: str
    price: int
    fee: int
    created_at: int
    deadline: int
    state: DealState = DealState.OFFERED


@dataclass
class _Receipt:
    tx_hash: str
    block_number: int
    block_time: int
    sender: str
    to: str
    value: int
    status: int
    events: list[ChainEvent] = field(default_factory=list)


class MockChain:
    """Deterministic chain double implementing the full backend Chain interface."""

    def __init__(self, chain_id: int = 31337):
        self.chain_id = chain_id
        self.relayer = RELAYER
        self.addresses = dict(ADDRESSES)
        self.eas_enabled = True
        self.time_offset = 0
        self.fee_bps = 100
        self.deal_ttl = 14 * 24 * 3600
        self.required_mask = REQUIRED_MASK_DEFAULT
        self.fail_next: str | None = None  # test hook: next relayer tx reverts with this reason

        self.parcels: dict[str, _Parcel] = {}
        self.docs: dict[str, dict[str, _Doc]] = {}
        self.tokens: dict[int, tuple[str, str]] = {}  # tokenId -> (owner, uri)
        self.deals: dict[int, _Deal] = {}
        self.active_deal: dict[str, int] = {}
        self.pending: dict[str, int] = {}
        self.liens: dict[int, dict] = {}
        self.caveats: dict[int, dict] = {}
        self.encumbrances: dict[str, int] = {}
        self.attestations: dict[str, dict] = {}

        self.block_number = 0
        self.receipts: dict[str, _Receipt] = {}
        self.events: list[ChainEvent] = []
        self._nonce = itertools.count(1)
        self._next_deal = itertools.count(1)
        self._next_lien = itertools.count(1)
        self._next_caveat = itertools.count(1)

    # ------------------------------------------------------------------ plumbing

    def now(self) -> int:
        return int(time.time()) + self.time_offset

    def _tx(self, sender: str, to_contract: str, value: int = 0) -> _Receipt:
        if self.fail_next:
            reason, self.fail_next = self.fail_next, None
            raise ChainRevert(reason)
        self.block_number += 1
        tx_hash = "0x" + hashlib.sha256(f"tx-{next(self._nonce)}-{self.block_number}".encode()).hexdigest()
        receipt = _Receipt(tx_hash, self.block_number, self.now(), _cs(sender), self.addresses[to_contract], value, 1)
        self.receipts[tx_hash] = receipt
        return receipt

    def _emit(self, receipt: _Receipt, contract: str, event: str, **args) -> None:
        ev = ChainEvent(
            contract=contract,
            event=event,
            block_number=receipt.block_number,
            tx_hash=receipt.tx_hash,
            log_index=len(receipt.events),
            args=args,
            block_time=receipt.block_time,
            address=self.addresses[contract],
        )
        receipt.events.append(ev)
        self.events.append(ev)

    def _result(self, receipt: _Receipt, contract: str, value=None) -> TxResult:
        return TxResult(
            receipt.tx_hash, receipt.block_number, TransactionStatus.CONFIRMED, self.addresses[contract], self.chain_id, value
        )

    def _parcel(self, key: str) -> _Parcel:
        p = self.parcels.get(key)
        if not p:
            raise ChainRevert("PropertyNotFound")
        return p

    def _set_status(self, receipt: _Receipt, key: str, new: RegistryStatus, by: str) -> None:
        p = self._parcel(key)
        allowed = {
            RegistryStatus.REGISTERED: {RegistryStatus.VERIFIED, RegistryStatus.REVOKED},
            RegistryStatus.VERIFIED: {RegistryStatus.FROZEN, RegistryStatus.REVOKED},
            RegistryStatus.FROZEN: {RegistryStatus.VERIFIED, RegistryStatus.REVOKED},
        }.get(p.status, set())
        if new not in allowed:
            raise ChainRevert("InvalidStatusTransition", f"{p.status.name} -> {new.name}")
        old, p.status = p.status, new
        self._emit(receipt, "PropertyRegistry", "PropertyStatusChanged", propertyId=key, **{"from": int(old), "to": int(new)}, by=_cs(by))

    # ------------------------------------------------------------------ registry (BlockchainService compatible)

    async def register_property(self, property_id: str, owner: str, metadata_hash: str) -> BlockchainRegistrationResult:
        key = property_key(property_id)
        if key in self.parcels:
            raise BlockchainTransactionError("Property already exists on mock chain")
        r = self._tx(self.relayer, "PropertyRegistry")
        self.parcels[key] = _Parcel(_cs(owner), metadata_hash.lower(), r.block_time)
        self._emit(r, "PropertyRegistry", "PropertyRegistered", propertyId=key, owner=_cs(owner), metadataHash=metadata_hash.lower(), registeredAt=r.block_time)
        return BlockchainRegistrationResult(
            property_id, owner, metadata_hash, r.tx_hash, r.block_number, self.addresses["PropertyRegistry"], self.chain_id, TransactionStatus.CONFIRMED
        )

    async def verify_transaction_receipt(self, tx_hash, property_id, owner, metadata_hash) -> BlockchainRegistrationResult:
        receipt = self.receipts.get(tx_hash)
        key = property_key(property_id)
        if receipt is None:
            # Client-side registration simulated: record it as if the registrar had sent it.
            if key not in self.parcels:
                result = await self.register_property(property_id, owner, metadata_hash)
                return BlockchainRegistrationResult(property_id, owner, metadata_hash, result.transaction_hash, result.block_number, result.contract_address, self.chain_id, TransactionStatus.CONFIRMED)
            raise BlockchainTransactionError("Unable to verify blockchain transaction receipt")
        ev = next((e for e in receipt.events if e.event == "PropertyRegistered"), None)
        if not ev or ev.args["propertyId"] != key or ev.args["owner"] != _cs(owner) or ev.args["metadataHash"] != metadata_hash.lower():
            raise BlockchainTransactionError("PropertyRegistered event did not match requested registration")
        return BlockchainRegistrationResult(property_id, owner, metadata_hash, tx_hash, receipt.block_number, self.addresses["PropertyRegistry"], self.chain_id, TransactionStatus.CONFIRMED)

    async def get_property(self, property_id: str) -> BlockchainProperty:
        key = property_key(property_id)
        p = self.parcels.get(key)
        if not p:
            return BlockchainProperty(key, ZERO_ADDRESS, "0x" + "0" * 64, 0, False)
        return BlockchainProperty(key, p.owner, p.metadata_hash, p.registered_at, True)

    async def verify_property(self, property_id: str, expected_metadata_hash: str) -> bool:
        record = await self.get_property(property_id)
        if not record.exists:
            raise BlockchainVerificationError("Property does not exist on blockchain")
        return record.metadata_hash.lower() == expected_metadata_hash.lower()

    async def property_status(self, property_id: str) -> RegistryStatus:
        p = self.parcels.get(property_key(property_id))
        return p.status if p else RegistryStatus.NONE

    async def property_owner(self, property_id: str) -> str | None:
        p = self.parcels.get(property_key(property_id))
        return p.owner if p else None

    async def set_property_status(self, property_id: str, status: RegistryStatus) -> TxResult:
        key = property_key(property_id)
        self._parcel(key)
        r = self._tx(self.relayer, "PropertyRegistry")
        self._set_status(r, key, RegistryStatus(status), self.relayer)
        return self._result(r, "PropertyRegistry")

    # ------------------------------------------------------------------ documents

    async def anchor_document(self, property_id: str, file_hash: str, content_hash: str, doc_type: int, cid: str) -> TxResult:
        key = property_key(property_id)
        self._parcel(key)
        if int(file_hash, 16) == 0:
            raise ChainRevert("InvalidHash")
        if not 0 <= doc_type < 7:
            raise ChainRevert("InvalidDocType")
        bucket = self.docs.setdefault(key, {})
        if file_hash.lower() in bucket:
            raise ChainRevert("DocumentAlreadyAnchored")
        r = self._tx(self.relayer, "DocumentRegistry")
        bucket[file_hash.lower()] = _Doc(content_hash.lower(), doc_type, cid)
        self._emit(r, "DocumentRegistry", "DocumentAnchored", propertyId=key, fileHash=file_hash.lower(), contentHash=content_hash.lower(), docType=doc_type, cid=cid)
        return self._result(r, "DocumentRegistry")

    async def revoke_document(self, property_id: str, file_hash: str, reason: str) -> TxResult:
        key = property_key(property_id)
        doc = self.docs.get(key, {}).get(file_hash.lower())
        if not doc:
            raise ChainRevert("DocumentNotFound")
        if doc.revoked:
            raise ChainRevert("DocumentAlreadyRevoked")
        r = self._tx(self.relayer, "DocumentRegistry")
        doc.revoked = True
        self._emit(r, "DocumentRegistry", "DocumentRevoked", propertyId=key, fileHash=file_hash.lower(), reason=reason)
        return self._result(r, "DocumentRegistry")

    async def is_document_anchored(self, property_id: str, file_hash: str) -> bool:
        doc = self.docs.get(property_key(property_id), {}).get(file_hash.lower())
        return bool(doc and not doc.revoked)

    async def documents_complete(self, property_id: str) -> bool:
        docs = [d for d in self.docs.get(property_key(property_id), {}).values() if not d.revoked]
        return all(any(d.doc_type == t for d in docs) for t in range(7) if self.required_mask & (1 << t))

    # ------------------------------------------------------------------ title NFT

    async def mint_title(self, property_id: str, uri: str) -> TxResult:
        key = property_key(property_id)
        p = self.parcels.get(key)
        if not p or p.status != RegistryStatus.VERIFIED:
            raise ChainRevert("PropertyNotVerified")
        if not await self.documents_complete(property_id):
            raise ChainRevert("DocumentsIncomplete")
        token_id = int(key, 16)
        if token_id in self.tokens:
            raise ChainRevert("AlreadyMinted")
        r = self._tx(self.relayer, "PropertyTitleNFT")
        self.tokens[token_id] = (p.owner, uri)
        self._emit(r, "PropertyTitleNFT", "Transfer", **{"from": ZERO_ADDRESS, "to": p.owner, "tokenId": token_id})
        self._emit(r, "PropertyTitleNFT", "Locked", tokenId=token_id)
        self._emit(r, "PropertyTitleNFT", "TitleMinted", propertyId=key, tokenId=token_id, owner=p.owner, tokenURI=uri)
        return self._result(r, "PropertyTitleNFT", token_id)

    async def burn_title(self, property_id: str) -> TxResult:
        key = property_key(property_id)
        if self._parcel(key).status != RegistryStatus.REVOKED:
            raise ChainRevert("PropertyNotRevoked")
        token_id = int(key, 16)
        if token_id not in self.tokens:
            raise ChainRevert("ERC721NonexistentToken")
        r = self._tx(self.relayer, "PropertyTitleNFT")
        owner, _ = self.tokens.pop(token_id)
        self._emit(r, "PropertyTitleNFT", "Transfer", **{"from": owner, "to": ZERO_ADDRESS, "tokenId": token_id})
        return self._result(r, "PropertyTitleNFT")

    async def title_owner(self, token_id: int) -> str | None:
        t = self.tokens.get(int(token_id))
        return t[0] if t else None

    async def token_uri(self, token_id: int) -> str | None:
        t = self.tokens.get(int(token_id))
        return t[1] if t else None

    # ------------------------------------------------------------------ escrow

    async def escrow_fee_bps(self) -> int:
        return self.fee_bps

    def quote(self, price: int) -> tuple[int, int]:
        fee = price * self.fee_bps // 10_000
        return fee, price + fee

    def _tradable(self, key: str) -> str:
        p = self.parcels.get(key)
        if not p or p.status != RegistryStatus.VERIFIED:
            raise ChainRevert("PropertyNotTradable")
        if self.encumbrances.get(key, 0) > 0:
            raise ChainRevert("PropertyEncumbered")
        token = self.tokens.get(int(key, 16))
        if not token:
            raise ChainRevert("NotTokenized")
        if token[0] != p.owner:
            raise ChainRevert("SellerMismatch")
        return p.owner

    def _deal(self, deal_id: int, expected: DealState) -> _Deal:
        d = self.deals.get(deal_id)
        if not d or d.state != expected:
            raise ChainRevert("InvalidState")
        return d

    def _not_expired(self, d: _Deal) -> None:
        if self.now() > d.deadline:
            raise ChainRevert("DealExpired")

    def _refund(self, d: _Deal) -> None:
        self.active_deal.pop(d.key, None)
        self.pending[d.buyer] = self.pending.get(d.buyer, 0) + d.price + d.fee

    async def get_deal(self, deal_id: int) -> DealView | None:
        d = self.deals.get(int(deal_id))
        if not d:
            return None
        return DealView(int(deal_id), d.key, d.buyer, d.seller, d.price, d.fee, d.created_at, d.deadline, d.state)

    async def active_deal_of(self, property_id: str) -> int:
        return self.active_deal.get(property_key(property_id), 0)

    async def pending_withdrawal(self, address: str) -> int:
        return self.pending.get(_cs(address), 0)

    async def approve_deal(self, deal_id: int) -> TxResult:
        d = self._deal(deal_id, DealState.ACCEPTED)
        self._not_expired(d)
        r = self._tx(self.relayer, "EscrowManager")
        d.state = DealState.APPROVED
        self._emit(r, "EscrowManager", "DealApproved", dealId=deal_id, propertyId=d.key, officer=self.relayer)
        return self._result(r, "EscrowManager")

    async def complete_deal(self, deal_id: int, sender: str | None = None) -> TxResult:
        d = self._deal(deal_id, DealState.APPROVED)
        self._not_expired(d)
        seller = self._tradable(d.key)
        if seller != d.seller:
            raise ChainRevert("SellerMismatch")
        r = self._tx(sender or self.relayer, "EscrowManager")
        d.state = DealState.COMPLETED
        self.active_deal.pop(d.key, None)
        self.pending[d.seller] = self.pending.get(d.seller, 0) + d.price
        treasury = self.relayer
        self.pending[treasury] = self.pending.get(treasury, 0) + d.fee
        token_id = int(d.key, 16)
        self.tokens[token_id] = (d.buyer, self.tokens[token_id][1])
        self.parcels[d.key].owner = d.buyer
        self._emit(r, "PropertyTitleNFT", "Transfer", **{"from": d.seller, "to": d.buyer, "tokenId": token_id})
        self._emit(r, "PropertyTitleNFT", "TitleConveyed", tokenId=token_id, **{"from": d.seller, "to": d.buyer})
        self._emit(r, "PropertyRegistry", "OwnershipUpdated", propertyId=d.key, **{"from": d.seller, "to": d.buyer})
        self._emit(r, "EscrowManager", "DealCompleted", dealId=deal_id, propertyId=d.key, buyer=d.buyer, seller=d.seller, price=d.price, fee=d.fee)
        return self._result(r, "EscrowManager")

    async def cancel_deal(self, deal_id: int, sender: str | None = None) -> TxResult:
        """Officer (relayer) cancellation, or a party when `sender` is given."""
        d = self.deals.get(int(deal_id))
        if not d:
            raise ChainRevert("InvalidState")
        caller = _cs(sender) if sender else self.relayer
        is_officer = caller == self.relayer
        is_party = caller in (d.buyer, d.seller)
        if d.state in (DealState.OFFERED, DealState.ACCEPTED):
            if not (is_party or is_officer):
                raise ChainRevert("NotAuthorized")
        elif d.state == DealState.APPROVED:
            if not is_officer:
                raise ChainRevert("NotAuthorized")
        else:
            raise ChainRevert("InvalidState")
        r = self._tx(caller, "EscrowManager")
        d.state = DealState.CANCELLED
        self._refund(d)
        self._emit(r, "EscrowManager", "DealCancelled", dealId=deal_id, propertyId=d.key, by=caller)
        return self._result(r, "EscrowManager")

    async def expire_deal(self, deal_id: int) -> TxResult:
        d = self.deals.get(int(deal_id))
        if not d or d.state not in (DealState.OFFERED, DealState.ACCEPTED, DealState.APPROVED):
            raise ChainRevert("InvalidState")
        if self.now() <= d.deadline:
            raise ChainRevert("DealNotExpired")
        r = self._tx(self.relayer, "EscrowManager")
        d.state = DealState.EXPIRED
        self._refund(d)
        self._emit(r, "EscrowManager", "DealLapsed", dealId=deal_id, propertyId=d.key)
        return self._result(r, "EscrowManager")

    # ---- user-signed transactions (simulate MetaMask in tests / mock mode)

    def user_offer(self, buyer: str, property_id: str, price: int) -> str:
        key = property_key(property_id)
        buyer = _cs(buyer)
        if price <= 0:
            raise ChainRevert("InvalidPrice")
        seller = self._tradable(key)
        if buyer == seller:
            raise ChainRevert("BuyerIsSeller")
        if self.active_deal.get(key):
            raise ChainRevert("ActiveDealExists")
        fee, total = self.quote(price)
        r = self._tx(buyer, "EscrowManager", total)
        deal_id = next(self._next_deal)
        deadline = self.now() + self.deal_ttl
        self.deals[deal_id] = _Deal(key, buyer, seller, price, fee, self.now(), deadline)
        self.active_deal[key] = deal_id
        self._emit(r, "EscrowManager", "DealOffered", dealId=deal_id, propertyId=key, buyer=buyer, seller=seller, price=price, fee=fee, deadline=deadline)
        return r.tx_hash

    def user_accept(self, seller: str, deal_id: int) -> str:
        d = self._deal(deal_id, DealState.OFFERED)
        self._not_expired(d)
        if _cs(seller) != d.seller or self.parcels[d.key].owner != d.seller:
            raise ChainRevert("NotAuthorized")
        r = self._tx(seller, "EscrowManager")
        d.state = DealState.ACCEPTED
        self._emit(r, "EscrowManager", "DealAccepted", dealId=deal_id, propertyId=d.key, seller=d.seller)
        return r.tx_hash

    def user_cancel(self, caller: str, deal_id: int) -> str:
        d = self.deals.get(int(deal_id))
        if not d or d.state not in (DealState.OFFERED, DealState.ACCEPTED) or _cs(caller) not in (d.buyer, d.seller):
            raise ChainRevert("NotAuthorized")
        r = self._tx(caller, "EscrowManager")
        d.state = DealState.CANCELLED
        self._refund(d)
        self._emit(r, "EscrowManager", "DealCancelled", dealId=deal_id, propertyId=d.key, by=_cs(caller))
        return r.tx_hash

    def user_withdraw(self, account: str) -> str:
        account = _cs(account)
        amount = self.pending.get(account, 0)
        if amount == 0:
            raise ChainRevert("NothingToWithdraw")
        r = self._tx(account, "EscrowManager")
        self.pending[account] = 0
        self._emit(r, "EscrowManager", "Withdrawn", account=account, amount=amount)
        return r.tx_hash

    # ------------------------------------------------------------------ liens & caveats

    def _encumber(self, r: _Receipt, key: str, delta: int) -> None:
        before = self.encumbrances.get(key, 0)
        after = before + delta
        self.encumbrances[key] = after
        status = self.parcels[key].status
        if before == 0 and after == 1 and status == RegistryStatus.VERIFIED:
            self._set_status(r, key, RegistryStatus.FROZEN, self.addresses["LienRegistry"])
        elif before == 1 and after == 0 and status == RegistryStatus.FROZEN:
            self._set_status(r, key, RegistryStatus.VERIFIED, self.addresses["LienRegistry"])

    async def register_lien(self, property_id: str, lender: str, reference_hash: str, cid: str) -> TxResult:
        key = property_key(property_id)
        self._parcel(key)
        r = self._tx(self.relayer, "LienRegistry")
        lien_id = next(self._next_lien)
        self.liens[lien_id] = {"key": key, "lender": _cs(lender), "active": True}
        self._emit(r, "LienRegistry", "LienRegistered", lienId=lien_id, propertyId=key, lender=_cs(lender), referenceHash=reference_hash.lower(), cid=cid)
        self._encumber(r, key, +1)
        return self._result(r, "LienRegistry", lien_id)

    async def release_lien(self, lien_id: int) -> TxResult:
        lien = self.liens.get(int(lien_id))
        if not lien or not lien["active"]:
            raise ChainRevert("LienNotActive")
        r = self._tx(self.relayer, "LienRegistry")
        lien["active"] = False
        self._emit(r, "LienRegistry", "LienReleased", lienId=int(lien_id), propertyId=lien["key"], by=self.relayer)
        self._encumber(r, lien["key"], -1)
        return self._result(r, "LienRegistry")

    async def file_caveat(self, property_id: str, filer: str, cid: str) -> TxResult:
        key = property_key(property_id)
        self._parcel(key)
        r = self._tx(self.relayer, "LienRegistry")
        caveat_id = next(self._next_caveat)
        self.caveats[caveat_id] = {"key": key, "filer": _cs(filer), "state": CaveatState.OPEN}
        self._emit(r, "LienRegistry", "CaveatFiled", caveatId=caveat_id, propertyId=key, filer=_cs(filer), cid=cid)
        self._encumber(r, key, +1)
        return self._result(r, "LienRegistry", caveat_id)

    async def resolve_caveat(self, caveat_id: int, upheld: bool) -> TxResult:
        cav = self.caveats.get(int(caveat_id))
        if not cav or cav["state"] != CaveatState.OPEN:
            raise ChainRevert("CaveatNotOpen")
        r = self._tx(self.relayer, "LienRegistry")
        cav["state"] = CaveatState.UPHELD if upheld else CaveatState.DISMISSED
        self._emit(r, "LienRegistry", "CaveatResolved", caveatId=int(caveat_id), propertyId=cav["key"], upheld=upheld, officer=self.relayer)
        if upheld and self.parcels[cav["key"]].status != RegistryStatus.REVOKED:
            self._set_status(r, cav["key"], RegistryStatus.REVOKED, self.addresses["LienRegistry"])
        self._encumber(r, cav["key"], -1)
        return self._result(r, "LienRegistry")

    async def is_encumbered(self, property_id: str) -> bool:
        return self.encumbrances.get(property_key(property_id), 0) > 0

    # ------------------------------------------------------------------ attestations (EAS)

    async def attest(self, schema_name: str, values: list, recipient: str = ZERO_ADDRESS) -> TxResult | None:
        if not self.eas_enabled:
            return None
        types = SCHEMA_TYPES[schema_name]
        data = abi_encode(types, values)
        r = self._tx(self.relayer, "EAS")
        uid = Web3.to_hex(Web3.keccak(data + r.tx_hash.encode()))
        suid = schema_uid(schema_name)
        self.attestations[uid] = {"schema": suid, "data": data, "attester": self.relayer, "recipient": _cs(recipient), "time": r.block_time}
        self._emit(r, "EAS", "Attested", recipient=_cs(recipient), attester=self.relayer, uid=uid, schemaUID=suid)
        return self._result(r, "EAS", uid)

    # ------------------------------------------------------------------ receipts & logs

    async def latest_block(self) -> int:
        return self.block_number

    async def get_events(self, from_block: int, to_block: int) -> list[ChainEvent]:
        return [e for e in self.events if from_block <= e.block_number <= to_block]

    async def get_receipt_events(self, tx_hash: str) -> list[ChainEvent]:
        receipt = self.receipts.get(tx_hash)
        if not receipt:
            raise BlockchainTransactionError("Transaction not found")
        return list(receipt.events)

    async def get_transaction_details(self, tx_hash: str) -> TxDetails | None:
        r = self.receipts.get(tx_hash)
        if not r:
            return None
        return TxDetails(r.tx_hash, "confirmed", r.block_number, r.block_time, r.sender, r.to, r.value, 52_000, 1_000_000_000, self.chain_id, list(r.events))

    def contract_addresses(self) -> dict[str, str]:
        return dict(self.addresses)

    def info(self) -> dict:
        s = get_settings()
        return {"mode": "mock", "chain_id": self.chain_id, "contracts": self.contract_addresses(), "relayer": self.relayer,
                "eas_enabled": self.eas_enabled, "explorer_url": s.polygon_explorer_url}
