"""Public, unauthenticated verification (QR codes / title search). Returns only
non-sensitive fields; owner wallets are masked. Rate limited."""
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from chain import get_chain
from chain.attestations import easscan_url
from core.errors import bad_request, not_found
from core.ratelimit import limiter
from database import get_db
from liens.models import Caveat, CaveatStatus, Lien, LienStatus
from propertyRegistration.models.document import DocumentStatus, PropertyDocument
from propertyRegistration.models.property import Property

router = APIRouter(prefix="/public", tags=["Public Verification"])
HIDDEN_STATUSES = ("PENDING_BLOCKCHAIN", "FAILED")


def mask_wallet(wallet: str | None) -> str | None:
    return f"{wallet[:6]}…{wallet[-4:]}" if wallet and len(wallet) > 12 else wallet


async def _lookup(db: AsyncSession, ident: str) -> Property | None:
    try:
        return await db.get(Property, UUID(ident))
    except ValueError:
        return await db.scalar(select(Property).where(func.upper(Property.property_id) == ident.upper()))


@router.get("/properties/{ident}")
@limiter.limit("60/minute")
async def public_property(request: Request, ident: str, db: AsyncSession = Depends(get_db), chain=Depends(get_chain)):
    prop = await _lookup(db, ident)
    if not prop or prop.registration_status in HIDDEN_STATUSES:
        raise not_found("Property")
    try:
        chain_status = (await chain.property_status(prop.property_id)).name
        chain_owner = await chain.property_owner(prop.property_id)
        metadata_ok = await chain.verify_property(prop.property_id, prop.metadata_hash)
        reachable = True
    except Exception:
        chain_status, chain_owner, metadata_ok, reachable = None, None, None, False
    docs = await db.scalars(select(PropertyDocument).where(PropertyDocument.property_id == prop.id,
                                                           PropertyDocument.status == DocumentStatus.VERIFIED.value))
    liens = await db.scalar(select(func.count()).select_from(Lien).where(Lien.property_id == prop.id, Lien.status == LienStatus.ACTIVE.value))
    caveats = await db.scalar(select(func.count()).select_from(Caveat).where(Caveat.property_id == prop.id, Caveat.status == CaveatStatus.OPEN.value))
    return {
        "id": str(prop.id), "property_id": prop.property_id, "title": prop.title, "property_type": prop.property_type,
        "city": prop.city, "district": prop.district, "state": prop.state, "survey_number": prop.survey_number, "ulpin": prop.ulpin,
        "area": str(prop.area) if prop.area is not None else None, "registration_status": prop.registration_status,
        "owner": mask_wallet(prop.owner_wallet),
        "on_chain": {"reachable": reachable, "status": chain_status, "owner": mask_wallet(chain_owner),
                     "owner_matches": (chain_owner or "").lower() == prop.owner_wallet.lower() if chain_owner else None,
                     "metadata_hash": prop.metadata_hash, "metadata_verified": metadata_ok,
                     "registration_tx": prop.transaction_hash, "chain_id": prop.network_chain_id},
        "title_nft": {"token_id": prop.token_id, "contract": prop.token_contract, "mint_tx": prop.mint_tx_hash} if prop.token_id else None,
        "documents": [{"doc_type": d.doc_type, "keccak256_hash": d.keccak256_hash, "ipfs_cid": None if d.is_mock_cid else d.ipfs_cid,
                       "anchored_tx": d.anchored_tx_hash, "attestation_uid": d.attestation_uid} for d in docs],
        "encumbrance": {"status": "DISPUTED" if caveats else ("ENCUMBERED" if liens else "CLEAR"),
                        "active_liens": int(liens or 0), "open_caveats": int(caveats or 0)},
        "attestation": {"uid": prop.attestation_uid, "url": easscan_url(chain.chain_id, prop.attestation_uid)} if prop.attestation_uid else None,
        "boundary": prop.boundary_geojson, "boundary_hash": prop.boundary_hash,
    }


@router.get("/parcels")
@limiter.limit("30/minute")
async def public_parcels(request: Request, bbox: str = Query(..., description="minLon,minLat,maxLon,maxLat"), db: AsyncSession = Depends(get_db)):
    try:
        min_lon, min_lat, max_lon, max_lat = (float(x) for x in bbox.split(","))
    except ValueError as exc:
        raise bad_request("bbox must be minLon,minLat,maxLon,maxLat") from exc
    if not (min_lon < max_lon and min_lat < max_lat) or (max_lon - min_lon) * (max_lat - min_lat) > 4:
        raise bad_request("bbox is invalid or too large (max 4 square degrees)")
    rows = (await db.execute(
        text("SELECT id, property_id, title, registration_status, boundary_geojson FROM properties "
             "WHERE boundary IS NOT NULL AND registration_status NOT IN ('PENDING_BLOCKCHAIN','FAILED','REJECTED') "
             "AND ST_Intersects(boundary, ST_MakeEnvelope(:a, :b, :c, :d, 4326)) LIMIT 500"),
        {"a": min_lon, "b": min_lat, "c": max_lon, "d": max_lat},
    )).all()
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": r.boundary_geojson,
         "properties": {"id": str(r.id), "property_id": r.property_id, "title": r.title, "status": r.registration_status}}
        for r in rows]}
