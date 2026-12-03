"""Web3 implementation of the backend chain interface (Hardhat localhost / Polygon Amoy).

All relayer transactions go through `_send`, which estimates gas first (so reverts
surface as readable custom-error names without spending gas), allocates nonces under
a lock, and waits for the receipt outside the lock.
"""
import asyncio
import json
import logging
import threading
from functools import cached_property
from pathlib import Path
from typing import Any

from eth_abi import encode as abi_encode
from eth_account import Account
from web3 import Web3
from web3.exceptions import (
    ContractCustomError,
    ContractLogicError,
    ContractPanicError,
    TimeExhausted,
    TransactionNotFound,
    Web3Exception,
)

from chain.attestations import SCHEMA_TYPES, schema_uid
from chain.types import (
    ZERO_ADDRESS,
    ZERO_HASH,
    ChainEvent,
    ChainRevert,
    ChainUnavailable,
    DealState,
    DealView,
    RegistryStatus,
    TxDetails,
    TxResult,
    hex32,
    normalize_args,
    property_key,
    to_bytes32,
)
from core.settings import Settings
from propertyRegistration.core.exceptions import BlockchainTransactionError, BlockchainVerificationError
from propertyRegistration.services.blockchain.blockchain_interface import (
    BlockchainProperty,
    BlockchainRegistrationResult,
    TransactionStatus,
)

log = logging.getLogger("tokenestate.chain")
ABI_DIR = Path(__file__).resolve().parent / "abi"
CONTRACT_SETTINGS = {
    "PropertyRegistry": "property_registry_address",
    "DocumentRegistry": "document_registry_address",
    "PropertyTitleNFT": "title_nft_address",
    "EscrowManager": "escrow_manager_address",
    "LienRegistry": "lien_registry_address",
}


def _load_abi(name: str) -> list:
    return json.loads((ABI_DIR / f"{name}.json").read_text(encoding="utf-8"))


class Web3Chain:
    def __init__(self, settings: Settings):
        self.settings = settings
        if not settings.polygon_rpc_url or not settings.registrar_private_key:
            raise ChainUnavailable("POLYGON_RPC_URL and REGISTRAR_PRIVATE_KEY are required for BLOCKCHAIN_SERVICE=polygon")
        self.w3 = Web3(Web3.HTTPProvider(settings.polygon_rpc_url, request_kwargs={"timeout": 30}))
        if not self.w3.is_connected():
            raise ChainUnavailable("Unable to connect to the configured RPC endpoint")
        self.chain_id = int(self.w3.eth.chain_id)
        if self.chain_id != settings.polygon_chain_id:
            raise ChainUnavailable(f"RPC chain id {self.chain_id} does not match POLYGON_CHAIN_ID={settings.polygon_chain_id}")
        self.account = Account.from_key(settings.registrar_private_key)
        self.relayer = self.account.address

        manifest = settings.load_manifest()
        addresses: dict[str, str] = {}
        for name, setting in CONTRACT_SETTINGS.items():
            addr = getattr(settings, setting) or manifest.get("contracts", {}).get(name, {}).get("address", "")
            if addr:
                addresses[name] = Web3.to_checksum_address(addr)
        eas_cfg = manifest.get("eas") or {}
        eas_addr = settings.eas_address or eas_cfg.get("address", "")
        if eas_addr:
            addresses["EAS"] = Web3.to_checksum_address(eas_addr)
        if "PropertyRegistry" not in addresses:
            raise ChainUnavailable(f"No PropertyRegistry address: deploy contracts or set PROPERTY_REGISTRY_ADDRESS (manifest: {settings.manifest_path()})")
        self.addresses = addresses
        self.deploy_block = int(manifest.get("deployBlock", 0))
        self.schema_uids = {**{n: schema_uid(n) for n in SCHEMA_TYPES}, **eas_cfg.get("schemas", {})}
        self.eas_enabled = "EAS" in addresses

        self.contracts = {n: self.w3.eth.contract(address=a, abi=_load_abi(n)) for n, a in addresses.items()}
        self._lock = threading.Lock()
        self._next_nonce: int | None = None
        self._block_times: dict[int, int] = {}

    # ------------------------------------------------------------------ helpers

    def _c(self, name: str):
        c = self.contracts.get(name)
        if c is None:
            raise ChainUnavailable(f"{name} is not deployed/configured on chain {self.chain_id}")
        return c

    @cached_property
    def _topic_map(self) -> dict[tuple[str, str], tuple[str, str]]:
        out = {}
        for name, contract in self.contracts.items():
            for item in contract.abi:
                if item.get("type") != "event":
                    continue
                sig = f"{item['name']}({','.join(self._abi_type(i) for i in item['inputs'])})"
                out[(contract.address.lower(), Web3.to_hex(Web3.keccak(text=sig)))] = (name, item["name"])
        return out

    @staticmethod
    def _abi_type(item: dict) -> str:
        if item["type"].startswith("tuple"):
            inner = ",".join(Web3Chain._abi_type(c) for c in item["components"])
            return f"({inner}){item['type'][5:]}"
        return item["type"]

    @cached_property
    def _error_selectors(self) -> dict[str, str]:
        out = {}
        for contract in self.contracts.values():
            for item in contract.abi:
                if item.get("type") == "error":
                    sig = f"{item['name']}({','.join(self._abi_type(i) for i in item['inputs'])})"
                    out[Web3.to_hex(Web3.keccak(text=sig))[:10]] = item["name"]
        return out

    def _revert(self, exc: Exception) -> ChainRevert:
        data = getattr(exc, "data", None)
        if isinstance(data, dict):
            data = data.get("data")
        if isinstance(data, str) and data.startswith("0x") and len(data) >= 10:
            name = self._error_selectors.get(data[:10].lower())
            if name:
                return ChainRevert(name)
        message = getattr(exc, "message", None) or str(exc)
        return ChainRevert("ExecutionReverted", message[:200])

    def _fees(self) -> dict[str, int]:
        if self.chain_id == 31337:
            return {"gasPrice": int(self.w3.eth.gas_price)}
        base = int(self.w3.eth.get_block("latest").get("baseFeePerGas") or self.w3.eth.gas_price)
        try:
            priority = max(int(self.w3.eth.max_priority_fee), Web3.to_wei(30, "gwei"))
        except Web3Exception:
            priority = Web3.to_wei(30, "gwei")
        return {"maxFeePerGas": base * 2 + priority, "maxPriorityFeePerGas": priority}

    def _send_sync(self, fn, value: int = 0):
        with self._lock:
            try:
                gas = fn.estimate_gas({"from": self.relayer, "value": value})
            except (ContractCustomError, ContractLogicError, ContractPanicError) as exc:
                raise self._revert(exc) from exc
            nonce = int(self.w3.eth.get_transaction_count(self.relayer, "pending"))
            if self._next_nonce is not None:
                nonce = max(nonce, self._next_nonce)
            params = {"from": self.relayer, "nonce": nonce, "chainId": self.chain_id, "gas": int(gas * 1.25) + 10_000, "value": value, **self._fees()}
            tx = fn.build_transaction(params)
            signed = self.account.sign_transaction(tx)
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
            self._next_nonce = nonce + 1
        try:
            receipt = self.w3.eth.wait_for_transaction_receipt(
                tx_hash, timeout=self.settings.blockchain_confirmation_timeout, poll_latency=self.settings.blockchain_poll_interval
            )
        except TimeExhausted:
            return Web3.to_hex(tx_hash), None
        if receipt["status"] != 1:
            raise ChainRevert("TransactionFailed", Web3.to_hex(tx_hash))
        return Web3.to_hex(tx_hash), receipt

    async def _send(self, contract: str, fn, value: int = 0, returns: tuple[str, str] | None = None) -> TxResult:
        """Send a relayer tx; `returns=(event, arg)` extracts an id from the receipt."""
        tx_hash, receipt = await asyncio.to_thread(self._send_sync, fn, value)
        address = self._c(contract).address
        if receipt is None:
            return TxResult(tx_hash, None, TransactionStatus.CONFIRMATION_TIMEOUT, address, self.chain_id)
        value_out = None
        if returns:
            for ev in self._decode_logs(receipt["logs"], receipt["blockNumber"], None):
                if ev.event == returns[0]:
                    value_out = ev.args.get(returns[1])
                    break
        return TxResult(tx_hash, int(receipt["blockNumber"]), TransactionStatus.CONFIRMED, address, self.chain_id, value_out)

    def _decode_logs(self, logs, block_number: int | None, block_time: int | None) -> list[ChainEvent]:
        events = []
        for lg in logs:
            topics = lg.get("topics") or []
            if not topics:
                continue
            key = (lg["address"].lower(), Web3.to_hex(topics[0]))
            hit = self._topic_map.get(key)
            if not hit:
                continue
            name, event_name = hit
            try:
                decoded = self.contracts[name].events[event_name]().process_log(lg)
            except Exception as exc:  # pragma: no cover - malformed log
                log.warning("Could not decode %s.%s: %s", name, event_name, exc)
                continue
            events.append(
                ChainEvent(
                    contract=name,
                    event=event_name,
                    block_number=int(lg["blockNumber"] if lg.get("blockNumber") is not None else block_number or 0),
                    tx_hash=Web3.to_hex(lg["transactionHash"]),
                    log_index=int(lg["logIndex"]),
                    args=normalize_args(dict(decoded["args"])),
                    block_time=block_time,
                    address=lg["address"],
                )
            )
        return events

    async def _call(self, fn):
        try:
            return await asyncio.to_thread(fn.call)
        except (ContractCustomError, ContractLogicError, ContractPanicError) as exc:
            raise self._revert(exc) from exc
        except Web3Exception as exc:
            raise ChainUnavailable(f"RPC call failed: {exc}") from exc

    # ------------------------------------------------------------------ registry

    async def register_property(self, property_id: str, owner: str, metadata_hash: str) -> BlockchainRegistrationResult:
        owner = Web3.to_checksum_address(owner)
        key = property_key(property_id)
        reg = self._c("PropertyRegistry")
        result = await self._send("PropertyRegistry", reg.functions.registerProperty(to_bytes32(key), owner, to_bytes32(metadata_hash)))
        if result.status == TransactionStatus.CONFIRMED:
            await self._check_registration(result.tx_hash, key, owner, metadata_hash)
        return BlockchainRegistrationResult(property_id, owner, metadata_hash, result.tx_hash, result.block_number, reg.address, self.chain_id, result.status)

    async def _check_registration(self, tx_hash: str, key: str, owner: str, metadata_hash: str) -> int:
        receipt = await asyncio.to_thread(
            self.w3.eth.wait_for_transaction_receipt, tx_hash, self.settings.blockchain_confirmation_timeout, self.settings.blockchain_poll_interval
        )
        if receipt["status"] != 1:
            raise BlockchainTransactionError("Registration transaction failed")
        events = [e for e in self._decode_logs(receipt["logs"], receipt["blockNumber"], None) if e.event == "PropertyRegistered"]
        if not events:
            raise BlockchainTransactionError("Transaction did not emit PropertyRegistered")
        a = events[0].args
        if a["propertyId"].lower() != key.lower() or a["owner"] != owner or a["metadataHash"].lower() != metadata_hash.lower():
            raise BlockchainTransactionError("PropertyRegistered event did not match requested registration")
        return int(receipt["blockNumber"])

    async def verify_transaction_receipt(self, tx_hash, property_id, owner, metadata_hash) -> BlockchainRegistrationResult:
        owner = Web3.to_checksum_address(owner)
        try:
            block = await self._check_registration(tx_hash, property_key(property_id), owner, metadata_hash)
        except TimeExhausted:
            return BlockchainRegistrationResult(property_id, owner, metadata_hash, tx_hash, None, self.addresses["PropertyRegistry"], self.chain_id, TransactionStatus.CONFIRMATION_TIMEOUT)
        except (Web3Exception, TransactionNotFound) as exc:
            raise BlockchainTransactionError("Unable to verify blockchain transaction receipt") from exc
        return BlockchainRegistrationResult(property_id, owner, metadata_hash, tx_hash, block, self.addresses["PropertyRegistry"], self.chain_id, TransactionStatus.CONFIRMED)

    async def get_property(self, property_id: str) -> BlockchainProperty:
        raw = await self._call(self._c("PropertyRegistry").functions.getProperty(to_bytes32(property_key(property_id))))
        return BlockchainProperty(hex32(raw[0]), raw[1], hex32(raw[2]), int(raw[3]), bool(raw[4]))

    async def verify_property(self, property_id: str, expected_metadata_hash: str) -> bool:
        record = await self.get_property(property_id)
        if not record.exists:
            raise BlockchainVerificationError("Property does not exist on blockchain")
        return record.metadata_hash.lower() == expected_metadata_hash.lower()

    async def property_status(self, property_id: str) -> RegistryStatus:
        return RegistryStatus(int(await self._call(self._c("PropertyRegistry").functions.statusOf(to_bytes32(property_key(property_id))))))

    async def property_owner(self, property_id: str) -> str | None:
        owner = await self._call(self._c("PropertyRegistry").functions.ownerOf(to_bytes32(property_key(property_id))))
        return None if owner == ZERO_ADDRESS else owner

    async def set_property_status(self, property_id: str, status: RegistryStatus) -> TxResult:
        reg = self._c("PropertyRegistry")
        return await self._send("PropertyRegistry", reg.functions.setStatus(to_bytes32(property_key(property_id)), int(status)))

    # ------------------------------------------------------------------ documents

    async def anchor_document(self, property_id: str, file_hash: str, content_hash: str, doc_type: int, cid: str) -> TxResult:
        docs = self._c("DocumentRegistry")
        fn = docs.functions.anchorDocument(to_bytes32(property_key(property_id)), to_bytes32(file_hash), to_bytes32(content_hash), int(doc_type), cid)
        return await self._send("DocumentRegistry", fn)

    async def revoke_document(self, property_id: str, file_hash: str, reason: str) -> TxResult:
        docs = self._c("DocumentRegistry")
        return await self._send("DocumentRegistry", docs.functions.revokeDocument(to_bytes32(property_key(property_id)), to_bytes32(file_hash), reason))

    async def is_document_anchored(self, property_id: str, file_hash: str) -> bool:
        return bool(await self._call(self._c("DocumentRegistry").functions.isAnchored(to_bytes32(property_key(property_id)), to_bytes32(file_hash))))

    async def documents_complete(self, property_id: str) -> bool:
        return bool(await self._call(self._c("DocumentRegistry").functions.areAllDocumentsVerified(to_bytes32(property_key(property_id)))))

    # ------------------------------------------------------------------ title NFT

    async def mint_title(self, property_id: str, uri: str) -> TxResult:
        nft = self._c("PropertyTitleNFT")
        return await self._send("PropertyTitleNFT", nft.functions.mint(to_bytes32(property_key(property_id)), uri), returns=("TitleMinted", "tokenId"))

    async def burn_title(self, property_id: str) -> TxResult:
        nft = self._c("PropertyTitleNFT")
        return await self._send("PropertyTitleNFT", nft.functions.burnRevoked(to_bytes32(property_key(property_id))))

    async def title_owner(self, token_id: int) -> str | None:
        try:
            return await self._call(self._c("PropertyTitleNFT").functions.ownerOf(int(token_id)))
        except ChainRevert:
            return None

    async def token_uri(self, token_id: int) -> str | None:
        try:
            return await self._call(self._c("PropertyTitleNFT").functions.tokenURI(int(token_id)))
        except ChainRevert:
            return None

    # ------------------------------------------------------------------ escrow

    async def escrow_fee_bps(self) -> int:
        return int(await self._call(self._c("EscrowManager").functions.feeBps()))

    async def get_deal(self, deal_id: int) -> DealView | None:
        raw = await self._call(self._c("EscrowManager").functions.getDeal(int(deal_id)))
        if int(raw[7]) == 0:
            return None
        return DealView(int(deal_id), hex32(raw[0]), raw[1], raw[2], int(raw[3]), int(raw[4]), int(raw[5]), int(raw[6]), DealState(int(raw[7])))

    async def active_deal_of(self, property_id: str) -> int:
        return int(await self._call(self._c("EscrowManager").functions.activeDealOf(to_bytes32(property_key(property_id)))))

    async def pending_withdrawal(self, address: str) -> int:
        return int(await self._call(self._c("EscrowManager").functions.pendingWithdrawals(Web3.to_checksum_address(address))))

    async def approve_deal(self, deal_id: int) -> TxResult:
        return await self._send("EscrowManager", self._c("EscrowManager").functions.approve(int(deal_id)))

    async def complete_deal(self, deal_id: int, sender: str | None = None) -> TxResult:
        return await self._send("EscrowManager", self._c("EscrowManager").functions.complete(int(deal_id)))

    async def cancel_deal(self, deal_id: int, sender: str | None = None) -> TxResult:
        return await self._send("EscrowManager", self._c("EscrowManager").functions.cancel(int(deal_id)))

    async def expire_deal(self, deal_id: int) -> TxResult:
        return await self._send("EscrowManager", self._c("EscrowManager").functions.expire(int(deal_id)))

    # ------------------------------------------------------------------ liens & caveats

    async def register_lien(self, property_id: str, lender: str, reference_hash: str, cid: str) -> TxResult:
        fn = self._c("LienRegistry").functions.registerLien(
            to_bytes32(property_key(property_id)), Web3.to_checksum_address(lender), to_bytes32(reference_hash), cid
        )
        return await self._send("LienRegistry", fn, returns=("LienRegistered", "lienId"))

    async def release_lien(self, lien_id: int) -> TxResult:
        return await self._send("LienRegistry", self._c("LienRegistry").functions.releaseLien(int(lien_id)))

    async def file_caveat(self, property_id: str, filer: str, cid: str) -> TxResult:
        fn = self._c("LienRegistry").functions.fileCaveat(to_bytes32(property_key(property_id)), Web3.to_checksum_address(filer), cid)
        return await self._send("LienRegistry", fn, returns=("CaveatFiled", "caveatId"))

    async def resolve_caveat(self, caveat_id: int, upheld: bool) -> TxResult:
        return await self._send("LienRegistry", self._c("LienRegistry").functions.resolveCaveat(int(caveat_id), bool(upheld)))

    async def is_encumbered(self, property_id: str) -> bool:
        if "LienRegistry" not in self.contracts:
            return False
        return bool(await self._call(self._c("LienRegistry").functions.isEncumbered(to_bytes32(property_key(property_id)))))

    # ------------------------------------------------------------------ attestations

    async def attest(self, schema_name: str, values: list, recipient: str = ZERO_ADDRESS) -> TxResult | None:
        if not self.eas_enabled:
            return None
        data = abi_encode(SCHEMA_TYPES[schema_name], values)
        request = (
            to_bytes32(self.schema_uids[schema_name]),
            (Web3.to_checksum_address(recipient), 0, True, to_bytes32(ZERO_HASH), data, 0),
        )
        return await self._send("EAS", self._c("EAS").functions.attest(request), returns=("Attested", "uid"))

    # ------------------------------------------------------------------ logs & receipts

    async def latest_block(self) -> int:
        return int(await asyncio.to_thread(lambda: self.w3.eth.block_number))

    def _block_time(self, number: int) -> int:
        if number not in self._block_times:
            self._block_times[number] = int(self.w3.eth.get_block(number)["timestamp"])
        return self._block_times[number]

    async def get_events(self, from_block: int, to_block: int) -> list[ChainEvent]:
        def fetch():
            logs = self.w3.eth.get_logs({"fromBlock": from_block, "toBlock": to_block, "address": list(self.addresses.values())})
            events = self._decode_logs(logs, None, None)
            return [ChainEvent(**{**e.__dict__, "block_time": self._block_time(e.block_number)}) for e in events]

        return await asyncio.to_thread(fetch)

    async def get_receipt_events(self, tx_hash: str) -> list[ChainEvent]:
        def fetch():
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=self.settings.blockchain_confirmation_timeout, poll_latency=self.settings.blockchain_poll_interval)
            if receipt["status"] != 1:
                raise BlockchainTransactionError("Transaction reverted on-chain")
            bt = self._block_time(int(receipt["blockNumber"]))
            return self._decode_logs(receipt["logs"], receipt["blockNumber"], bt)

        try:
            return await asyncio.to_thread(fetch)
        except (TransactionNotFound, TimeExhausted) as exc:
            raise BlockchainTransactionError("Transaction not found or not yet mined") from exc

    async def get_transaction_details(self, tx_hash: str) -> TxDetails | None:
        def fetch():
            try:
                tx = self.w3.eth.get_transaction(tx_hash)
            except TransactionNotFound:
                return None
            try:
                receipt = self.w3.eth.get_transaction_receipt(tx_hash)
            except TransactionNotFound:
                receipt = None
            block = tx.get("blockNumber")
            bt = self._block_time(int(block)) if block is not None else None
            events = self._decode_logs(receipt["logs"], block, bt) if receipt else []
            status = "pending" if receipt is None else ("confirmed" if receipt["status"] == 1 else "failed")
            return TxDetails(
                Web3.to_hex(tx["hash"]), status, block, bt, tx["from"], tx.get("to"), int(tx.get("value", 0)),
                int(receipt["gasUsed"]) if receipt else None, int(receipt.get("effectiveGasPrice", 0)) if receipt else None,
                self.chain_id, events,
            )

        return await asyncio.to_thread(fetch)

    def contract_addresses(self) -> dict[str, str]:
        return dict(self.addresses)

    def info(self) -> dict[str, Any]:
        return {"mode": "polygon", "chain_id": self.chain_id, "contracts": self.contract_addresses(), "relayer": self.relayer,
                "eas_enabled": self.eas_enabled, "explorer_url": self.settings.polygon_explorer_url, "deploy_block": self.deploy_block}
