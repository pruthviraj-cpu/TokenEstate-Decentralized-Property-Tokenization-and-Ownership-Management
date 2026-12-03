from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.models import ChainEventRecord
from authentication.models.models import User
from authentication.services.dependencies import AuthenticatedUser, get_current_principal, require_principal_roles
from core.errors import not_found
from database import get_db
from fraud.service import all_signals, risk_score
from liens.models import Caveat, CaveatStatus, Lien, LienStatus
from propertyRegistration.models.document import PropertyDocument
from propertyRegistration.models.property import Property
from transfers.models import OPEN_STATES, Transfer, TransferState

router = APIRouter(tags=["Fraud & Stats"])
FRAUD_ROLES = ("officer", "registrar", "auditor", "verifier")


@router.get("/fraud/overview")
async def fraud_overview(user: AuthenticatedUser = Depends(require_principal_roles(*FRAUD_ROLES)), db: AsyncSession = Depends(get_db)):
    signals = await all_signals(db)
    counts: dict[str, int] = {}
    for s in signals:
        counts[s["type"]] = counts.get(s["type"], 0) + 1
    flagged = {pid for s in signals for pid in s["property_ids"]}
    return {"total_signals": len(signals), "by_type": counts, "flagged_properties": len(flagged), "signals": signals}


@router.get("/fraud/properties/{property_id}")
async def fraud_for_property(property_id: UUID, user: AuthenticatedUser = Depends(require_principal_roles(*FRAUD_ROLES)),
                             db: AsyncSession = Depends(get_db)):
    if not await db.get(Property, property_id):
        raise not_found("Property")
    signals = [s for s in await all_signals(db) if str(property_id) in s["property_ids"]]
    return {"property_id": str(property_id), "risk_score": risk_score(signals), "signals": signals}


async def _count(db, model, *where) -> int:
    return int(await db.scalar(select(func.count()).select_from(model).where(*where)) or 0)


@router.get("/stats")
async def stats(user: AuthenticatedUser = Depends(get_current_principal), db: AsyncSession = Depends(get_db)):
    by_status = dict((await db.execute(select(Property.registration_status, func.count()).group_by(Property.registration_status))).all())
    by_transfer = dict((await db.execute(select(Transfer.state, func.count()).group_by(Transfer.state))).all())
    volume = await db.scalar(select(func.coalesce(func.sum(Transfer.price_wei), 0)).where(Transfer.state == TransferState.COMPLETED.value))
    doc_status = dict((await db.execute(select(PropertyDocument.status, func.count()).group_by(PropertyDocument.status))).all())
    return {
        "properties": {"total": sum(by_status.values()), "by_status": by_status,
                       "listed": await _count(db, Property, Property.is_listed.is_(True)),
                       "tokenized": await _count(db, Property, Property.token_id.is_not(None))},
        "documents": {"total": sum(doc_status.values()), "by_status": doc_status},
        "transfers": {"total": sum(by_transfer.values()), "by_state": by_transfer,
                      "open": sum(v for k, v in by_transfer.items() if k in {s for s in OPEN_STATES}),
                      "completed_volume_wei": str(volume or 0)},
        "encumbrances": {"active_liens": await _count(db, Lien, Lien.status == LienStatus.ACTIVE.value),
                         "open_caveats": await _count(db, Caveat, Caveat.status == CaveatStatus.OPEN.value)},
        "users": await _count(db, User),
        "chain_events": await _count(db, ChainEventRecord),
    }
