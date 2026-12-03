"""Geospatial parcel integrity (Phase 6): boundary validation, canonical hashing,
PostGIS overlap detection and declared-vs-computed area checks."""
import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession
from web3 import Web3

from core.errors import ApiError, bad_request
from core.settings import get_settings

SQFT_TO_SQM = Decimal("0.09290304")
COORD_DECIMALS = 7
EXCLUDED_STATUSES = ("REJECTED", "REVOKED", "FAILED")


@dataclass
class GeoCheck:
    geojson: dict[str, Any]
    canonical: str
    boundary_hash: str
    computed_area_sqm: Decimal | None = None
    flags: list[dict[str, Any]] = field(default_factory=list)


def _polygon_from(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise bad_request("boundary_geojson must be a GeoJSON object")
    if value.get("type") == "Feature":
        value = value.get("geometry") or {}
    if value.get("type") != "Polygon":
        raise bad_request("boundary_geojson must be a GeoJSON Polygon (or a Feature with a Polygon geometry)")
    rings = value.get("coordinates")
    if not isinstance(rings, list) or not rings:
        raise bad_request("Polygon has no coordinates")
    clean_rings = []
    for ring in rings:
        if not isinstance(ring, list) or len(ring) < 4:
            raise bad_request("Each polygon ring needs at least 4 positions (closed ring)")
        clean = []
        for pos in ring:
            if not isinstance(pos, (list, tuple)) or len(pos) < 2:
                raise bad_request("Invalid position in polygon ring")
            lon, lat = float(pos[0]), float(pos[1])
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise bad_request("Coordinates must be WGS84 [longitude, latitude]")
            clean.append([round(lon, COORD_DECIMALS), round(lat, COORD_DECIMALS)])
        if clean[0] != clean[-1]:
            raise bad_request("Polygon rings must be closed (first position equals last)")
        clean_rings.append(clean)
    return {"type": "Polygon", "coordinates": clean_rings}


def canonicalize_boundary(value: dict[str, Any]) -> tuple[dict[str, Any], str, str]:
    polygon = _polygon_from(value)
    canonical = json.dumps(polygon, separators=(",", ":"), sort_keys=True)
    return polygon, canonical, Web3.to_hex(Web3.keccak(text=canonical))


async def check_boundary(
    db: AsyncSession,
    boundary: dict[str, Any],
    *,
    declared_area_sqft: Decimal | None,
    exclude_property_id: str | None = None,
) -> GeoCheck:
    """Validates the polygon with PostGIS and enforces the overlap tolerance.

    Raises 400 for an invalid geometry and 409 (listing conflicting parcels) when the new
    parcel overlaps an existing live parcel by more than OVERLAP_TOLERANCE of its area."""
    settings = get_settings()
    polygon, canonical, boundary_hash = canonicalize_boundary(boundary)
    result = GeoCheck(polygon, canonical, boundary_hash)

    row = (
        await db.execute(
            text(
                "SELECT ST_IsValid(g) AS valid, ST_IsValidReason(g) AS reason, ST_Area(g::geography) AS area "
                "FROM (SELECT ST_SetSRID(ST_GeomFromGeoJSON(:gj), 4326) AS g) q"
            ),
            {"gj": canonical},
        )
    ).one()
    if not row.valid:
        raise bad_request(f"Invalid parcel boundary: {row.reason}")
    area = Decimal(str(round(row.area, 2)))
    if area <= 0:
        raise bad_request("Parcel boundary has zero area")
    result.computed_area_sqm = area

    overlaps = (
        await db.execute(
            text(
                "SELECT p.id, p.property_id, p.title, p.survey_number, "
                "ST_Area(ST_Intersection(p.boundary, q.g)::geography) / ST_Area(q.g::geography) AS ratio "
                "FROM properties p, (SELECT ST_SetSRID(ST_GeomFromGeoJSON(:gj), 4326) AS g) q "
                "WHERE p.boundary IS NOT NULL AND ST_Intersects(p.boundary, q.g) "
                "AND p.registration_status NOT IN :excluded "
                "AND (CAST(:exclude AS TEXT) IS NULL OR p.property_id <> :exclude) "
                "ORDER BY ratio DESC"
            ).bindparams(bindparam("excluded", expanding=True)),
            {"gj": canonical, "excluded": list(EXCLUDED_STATUSES), "exclude": exclude_property_id},
        )
    ).all()
    conflicts = [
        {"id": str(o.id), "property_id": o.property_id, "title": o.title, "survey_number": o.survey_number, "overlap_ratio": round(float(o.ratio), 4)}
        for o in overlaps
        if float(o.ratio) > 0
    ]
    blocking = [c for c in conflicts if c["overlap_ratio"] > settings.overlap_tolerance]
    if blocking:
        raise ApiError(
            409,
            json.dumps(
                {
                    "message": f"Parcel boundary overlaps {len(blocking)} registered parcel(s) beyond the {settings.overlap_tolerance:.0%} tolerance.",
                    "conflicts": blocking,
                }
            ),
        )
    if conflicts:
        result.flags.append({"type": "MINOR_OVERLAP", "detail": "Boundary touches registered parcels within tolerance", "parcels": conflicts})

    if declared_area_sqft:
        declared_sqm = Decimal(declared_area_sqft) * SQFT_TO_SQM
        if declared_sqm > 0:
            diff = abs(area - declared_sqm) / declared_sqm
            if diff > Decimal(str(settings.area_mismatch_tolerance)):
                result.flags.append(
                    {
                        "type": "AREA_MISMATCH",
                        "detail": f"Declared area {declared_sqm:.2f} m² differs from mapped area {area:.2f} m² by {diff:.0%}",
                        "declared_sqm": float(round(declared_sqm, 2)),
                        "computed_sqm": float(area),
                    }
                )
    return result
