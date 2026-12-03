"""Shared chain-layer types, enums and helpers (no Web3 connection required)."""
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from web3 import Web3

from propertyRegistration.core.exceptions import BlockchainConnectionError, BlockchainTransactionError
from propertyRegistration.services.blockchain.blockchain_interface import TransactionStatus

ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"
ZERO_HASH = "0x" + "0" * 64


class RegistryStatus(IntEnum):
    NONE = 0
    REGISTERED = 1
    VERIFIED = 2
    FROZEN = 3
    REVOKED = 4


class DocType(IntEnum):
    """Mirrors DocumentRegistry.DocType; the name is the API/DB value."""

    DEED = 0
    SEVEN_TWELVE = 1
    TAX_RECEIPT = 2
    SURVEY_MAP = 3
    ENCUMBRANCE = 4
    MUTATION = 5
    OTHER = 6


class DealState(IntEnum):
    NONE = 0
    OFFERED = 1
    ACCEPTED = 2
    APPROVED = 3
    COMPLETED = 4
    CANCELLED = 5
    EXPIRED = 6


class CaveatState(IntEnum):
    NONE = 0
    OPEN = 1
    UPHELD = 2
    DISMISSED = 3


class ChainRevert(BlockchainTransactionError):
    """A contract call reverted; `reason` is the custom error name when known."""

    def __init__(self, reason: str, detail: str = ""):
        self.reason = reason
        super().__init__(f"Transaction reverted: {reason}{(' - ' + detail) if detail else ''}")


class ChainUnavailable(BlockchainConnectionError):
    pass


@dataclass(frozen=True)
class TxResult:
    tx_hash: str
    block_number: int | None
    status: TransactionStatus
    contract_address: str | None = None
    chain_id: int | None = None
    return_value: Any = None  # decoded id (deal/lien/caveat/attestation uid) when applicable


@dataclass(frozen=True)
class ChainEvent:
    contract: str
    event: str
    block_number: int
    tx_hash: str
    log_index: int
    args: dict[str, Any]
    block_time: int | None = None
    address: str | None = None


@dataclass(frozen=True)
class DealView:
    deal_id: int
    property_key: str
    buyer: str
    seller: str
    price: int
    fee: int
    created_at: int
    deadline: int
    state: DealState


@dataclass
class TxDetails:
    tx_hash: str
    status: str
    block_number: int | None
    block_time: int | None
    from_address: str
    to_address: str | None
    value_wei: int
    gas_used: int | None
    effective_gas_price: int | None
    chain_id: int
    events: list[ChainEvent] = field(default_factory=list)


def property_key(property_id: str) -> str:
    """bytes32 registry key (0x-prefixed) for a PROP-... identifier."""
    return Web3.to_hex(Web3.keccak(text=property_id))


def token_id_for(property_id: str) -> int:
    return int(property_key(property_id), 16)


def to_bytes32(value: str) -> bytes:
    raw = bytes.fromhex(value.removeprefix("0x"))
    if len(raw) != 32:
        raise ValueError("expected a 32-byte hex value")
    return raw


def hex32(value: bytes | str) -> str:
    if isinstance(value, (bytes, bytearray)):
        return Web3.to_hex(value)
    return value if value.startswith("0x") else "0x" + value


def normalize_args(args: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe event args: bytes -> 0x hex, big ints -> str when > 2^53."""
    out: dict[str, Any] = {}
    for k, v in args.items():
        if isinstance(v, (bytes, bytearray)):
            out[k] = Web3.to_hex(v)
        elif isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2**53:
            out[k] = str(v)
        elif isinstance(v, (list, tuple)):
            out[k] = [Web3.to_hex(x) if isinstance(x, (bytes, bytearray)) else x for x in v]
        else:
            out[k] = v
    return out
