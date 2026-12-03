import hashlib
import json
from decimal import Decimal
from typing import Any, Mapping


def _normalize(value: Any) -> Any:
    if isinstance(value, Decimal):
        # Strip trailing zeros so the value typed at registration ("1200.5") and the value read
        # back from a NUMERIC(18,4) column ("1200.5000") canonicalise identically.
        return format(value.normalize(), "f")
    if isinstance(value, float):
        return _normalize(Decimal(str(value)))
    if isinstance(value, dict):
        return {str(k): _normalize(v) for k, v in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [_normalize(v) for v in value]
    return value


def canonicalize_metadata(metadata: dict[str, Any]) -> str:
    normalized = _normalize(metadata)
    return json.dumps(normalized, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def metadata_sha256(metadata: dict[str, Any]) -> str:
    canonical = canonicalize_metadata(metadata)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"0x{digest}"


METADATA_FIELDS = (
    "title", "survey_number", "property_type", "address", "city", "district", "state", "pin_code",
    "area", "land_type", "latitude", "longitude", "ownership_type", "government_registration_ref",
    "valuation_in_inr",
)


def build_property_metadata(source: Any, property_id: str) -> dict[str, Any]:
    """Canonical metadata document anchored on-chain. `source` is the registration request
    or the stored Property row; both produce the same dict (and therefore the same hash).
    Optional fields added in later versions (boundary_hash, ulpin) are included only when set,
    so hashes of older registrations stay valid."""
    get = (lambda k: source.get(k)) if isinstance(source, Mapping) else (lambda k: getattr(source, k, None))
    metadata: dict[str, Any] = {"version": 1, "property_id": property_id}
    for key in METADATA_FIELDS:
        value = get(key)
        metadata[key] = Decimal(str(value)) if isinstance(value, (int, float)) and not isinstance(value, bool) and key in {"area", "latitude", "longitude", "valuation_in_inr"} else value
    reg_date = get("registration_date")
    metadata["registration_date"] = reg_date.isoformat() if reg_date else None
    for optional in ("boundary_hash", "ulpin"):
        value = get(optional)
        if value:
            metadata[optional] = value
    return metadata
