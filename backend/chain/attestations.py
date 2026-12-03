"""EAS schema definitions shared by the deploy script, the relayer and the mock chain.

Keep SCHEMAS identical to contracts/scripts/deploy.ts: the schema UID is
keccak256(abi.encodePacked(schema, resolver=address(0), revocable=true)).
"""
from web3 import Web3

ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"

SCHEMAS: dict[str, str] = {
    "PropertyVerified": "bytes32 propertyId,bytes32 metadataHash,string notes",
    "DocumentForensics": "bytes32 propertyId,bytes32 fileHash,bytes32 contentHash,uint8 riskScore,string reportCid",
    "TransferApproved": "bytes32 propertyId,uint256 dealId",
    "LienReleased": "bytes32 propertyId,uint256 lienId",
}

SCHEMA_TYPES: dict[str, list[str]] = {
    name: [part.strip().split(" ")[0] for part in schema.split(",")] for name, schema in SCHEMAS.items()
}


def schema_uid(name: str) -> str:
    return Web3.to_hex(
        Web3.solidity_keccak(["string", "address", "bool"], [SCHEMAS[name], ZERO_ADDRESS, True])
    )


def easscan_url(chain_id: int, uid: str) -> str | None:
    hosts = {80002: "https://polygon-amoy.easscan.org", 137: "https://polygon.easscan.org"}
    host = hosts.get(chain_id)
    return f"{host}/attestation/view/{uid}" if host else None


async def try_attest(chain, schema_name: str, values: list, recipient: str = ZERO_ADDRESS) -> str | None:
    """Best-effort attestation: a missing/failed EAS must not roll back the business action
    (the on-chain registry already holds the authoritative state)."""
    import logging

    try:
        result = await chain.attest(schema_name, values, recipient)
    except Exception as exc:  # pragma: no cover - logged, not fatal
        logging.getLogger("tokenestate.attestations").warning("EAS attestation %s failed: %s", schema_name, exc)
        return None
    return result.return_value if result else None
