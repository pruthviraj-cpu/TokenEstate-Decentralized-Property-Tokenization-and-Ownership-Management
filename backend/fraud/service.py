"""Fraud intelligence: cross-record signals computed from the database.

Signals (each carries a severity and the records involved):
  DUPLICATE_SURVEY      same survey number + district registered more than once
  REUSED_DOCUMENT       the same file/content hash attached to different parcels
  FORGED_DOCUMENT       a document the forensics pipeline marked FRAUD_DETECTED
  RAPID_FLIP            >= 2 completed transfers of one parcel within 30 days
  BULK_REGISTRATION     one wallet registering many parcels within 24 hours
  BOUNDARY_OVERLAP      geo flags recorded at registration (minor overlap / area mismatch)
"""
from collections import defaultdict
from datetime import timedelta
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from propertyRegistration.models.document import DocumentStatus, PropertyDocument
from propertyRegistration.models.property import Property
from transfers.models import Transfer, TransferState

FLIP_WINDOW = timedelta(days=30)
BULK_WINDOW = timedelta(hours=24)
BULK_THRESHOLD = 5
SEVERITY_WEIGHT = {"HIGH": 40, "MEDIUM": 20, "LOW": 5}


def _signal(kind: str, severity: str, detail: str, property_ids, **extra) -> dict:
    return {"type": kind, "severity": severity, "detail": detail, "property_ids": sorted({str(p) for p in property_ids}), **extra}


async def duplicate_surveys(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(
        select(func.lower(Property.survey_number), func.lower(Property.district), func.array_agg(Property.id))
        .group_by(func.lower(Property.survey_number), func.lower(Property.district))
        .having(func.count() > 1)
    )).all()
    return [_signal("DUPLICATE_SURVEY", "HIGH", f"Survey number {s} in {d} is registered {len(ids)} times", ids, survey_number=s, district=d)
            for s, d, ids in rows]


async def reused_documents(db: AsyncSession) -> list[dict]:
    out = []
    for col, label in ((PropertyDocument.keccak256_hash, "file"), (PropertyDocument.content_keccak256_hash, "content")):
        rows = (await db.execute(
            select(col, func.array_agg(func.distinct(PropertyDocument.property_id)))
            .where(col.is_not(None))
            .group_by(col)
            .having(func.count(func.distinct(PropertyDocument.property_id)) > 1)
        )).all()
        out += [_signal("REUSED_DOCUMENT", "HIGH", f"Identical document {label} hash attached to {len(ids)} parcels", ids, hash=h, match=label)
                for h, ids in rows]
    return out


async def forged_documents(db: AsyncSession) -> list[dict]:
    docs = await db.scalars(select(PropertyDocument).where(PropertyDocument.status == DocumentStatus.FRAUD_DETECTED.value))
    return [_signal("FORGED_DOCUMENT", "HIGH", f"{d.doc_type} '{d.file_name}' flagged by forensics (risk {d.risk_score})", [d.property_id],
                    document_id=str(d.id), risk_score=d.risk_score) for d in docs]


async def rapid_flips(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(
        select(Transfer.property_id, Transfer.updated_at).where(Transfer.state == TransferState.COMPLETED.value).order_by(Transfer.property_id, Transfer.updated_at)
    )).all()
    by_prop: dict[UUID, list] = defaultdict(list)
    for pid, ts in rows:
        by_prop[pid].append(ts)
    out = []
    for pid, times in by_prop.items():
        for a, b in zip(times, times[1:]):
            if b - a <= FLIP_WINDOW:
                out.append(_signal("RAPID_FLIP", "MEDIUM", f"Parcel changed hands {len(times)} times; two transfers within {FLIP_WINDOW.days} days", [pid],
                                   transfers=len(times)))
                break
    return out


async def bulk_registrations(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(select(Property.owner_wallet, Property.created_at, Property.id).order_by(Property.owner_wallet, Property.created_at))).all()
    by_wallet: dict[str, list] = defaultdict(list)
    for wallet, created, pid in rows:
        by_wallet[wallet.lower()].append((created, pid))
    out = []
    for wallet, items in by_wallet.items():
        lo = 0
        for hi in range(len(items)):
            while items[hi][0] - items[lo][0] > BULK_WINDOW:
                lo += 1
            if hi - lo + 1 >= BULK_THRESHOLD:
                window = items[lo:hi + 1]
                out.append(_signal("BULK_REGISTRATION", "MEDIUM", f"Wallet {wallet} registered {len(window)} parcels within 24 hours",
                                   [p for _, p in window], wallet=wallet))
                break
    return out


async def geo_flags(db: AsyncSession) -> list[dict]:
    props = await db.scalars(select(Property).where(and_(Property.geo_flags.is_not(None), func.jsonb_array_length(Property.geo_flags) > 0)))
    out = []
    for p in props:
        for flag in p.geo_flags or []:
            related = [p.id] + [x["id"] for x in flag.get("parcels", [])]
            out.append(_signal("BOUNDARY_OVERLAP" if flag.get("type") == "MINOR_OVERLAP" else flag.get("type", "GEO"), "LOW", flag.get("detail", ""), related))
    return out


ALL_CHECKS = (duplicate_surveys, reused_documents, forged_documents, rapid_flips, bulk_registrations, geo_flags)


async def all_signals(db: AsyncSession) -> list[dict]:
    signals: list[dict] = []
    for check in ALL_CHECKS:
        signals += await check(db)
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    return sorted(signals, key=lambda s: order[s["severity"]])


def risk_score(signals: list[dict]) -> int:
    return min(100, sum(SEVERITY_WEIGHT[s["severity"]] for s in signals))
