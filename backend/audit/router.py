"""Phase 4: unified audit trail (indexed chain events + application audit records),
transaction lookup and chain info."""
import csv
import io
import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.models import AuditEvent, ChainEventRecord, ChainSync
from authentication.services.dependencies import INSTITUTIONAL_ROLES, AuthenticatedUser, get_current_principal
from chain import get_chain
from chain.attestations import easscan_url
from core.errors import not_found
from database import get_db
from propertyRegistration.models.property import Property

router = APIRouter(tags=["Audit & Chain"])
READ_ALL = INSTITUTIONAL_ROLES | {"auditor"}
MAX_EXPORT = 10_000


def _ts(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value else None


def _chain_row(e: ChainEventRecord) -> dict:
    return {"source": "chain", "id": f"c{e.id}", "occurred_at": _ts(e.block_time or e.created_at), "action": e.event_name,
            "contract": e.contract, "property_id": str(e.property_id) if e.property_id else None, "actor": e.actor,
            "actor_user_id": None, "role": None, "tx_hash": e.tx_hash, "block_number": e.block_number, "details": e.args}


def _app_row(e: AuditEvent) -> dict:
    return {"source": "app", "id": f"a{e.id}", "occurred_at": _ts(e.occurred_at), "action": e.action, "contract": None,
            "property_id": str(e.property_id) if e.property_id else None, "actor": e.actor_wallet, "actor_user_id": e.actor_user_id,
            "role": e.role, "tx_hash": e.tx_hash, "block_number": None, "details": e.details}


async def _owned_property_ids(db: AsyncSession, user: AuthenticatedUser) -> list[UUID]:
    conds = [Property.owner_user_id == user.user_id]
    if user.wallet_address:
        conds.append(func.lower(Property.owner_wallet) == user.wallet_address.lower())
    return list(await db.scalars(select(Property.id).where(or_(*conds))))


async def _collect(db, user, *, source, property_id, action, actor, tx_hash, since, until, limit) -> list[dict]:
    scoped = user.role not in READ_ALL
    owned = await _owned_property_ids(db, user) if scoped else None
    rows: list[dict] = []
    if source in ("all", "chain"):
        stmt = select(ChainEventRecord)
        if property_id:
            stmt = stmt.where(ChainEventRecord.property_id == property_id)
        if action:
            stmt = stmt.where(ChainEventRecord.event_name == action)
        if actor:
            stmt = stmt.where(func.lower(ChainEventRecord.actor) == actor.lower())
        if tx_hash:
            stmt = stmt.where(func.lower(ChainEventRecord.tx_hash) == tx_hash.lower())
        if since:
            stmt = stmt.where(ChainEventRecord.block_time >= since)
        if until:
            stmt = stmt.where(ChainEventRecord.block_time <= until)
        if scoped:
            conds = [ChainEventRecord.property_id.in_(owned)] if owned else []
            if user.wallet_address:
                conds.append(func.lower(ChainEventRecord.actor) == user.wallet_address.lower())
            stmt = stmt.where(or_(*conds)) if conds else stmt.where(False)
        stmt = stmt.order_by(ChainEventRecord.block_number.desc(), ChainEventRecord.log_index.desc()).limit(limit)
        rows += [_chain_row(e) for e in await db.scalars(stmt)]
    if source in ("all", "app"):
        stmt = select(AuditEvent)
        if property_id:
            stmt = stmt.where(AuditEvent.property_id == property_id)
        if action:
            stmt = stmt.where(AuditEvent.action == action)
        if actor:
            stmt = stmt.where(or_(func.lower(AuditEvent.actor_wallet) == actor.lower(), AuditEvent.actor_user_id == actor))
        if tx_hash:
            stmt = stmt.where(func.lower(AuditEvent.tx_hash) == tx_hash.lower())
        if since:
            stmt = stmt.where(AuditEvent.occurred_at >= since)
        if until:
            stmt = stmt.where(AuditEvent.occurred_at <= until)
        if scoped:
            conds = [AuditEvent.actor_user_id == user.user_id]
            if owned:
                conds.append(AuditEvent.property_id.in_(owned))
            stmt = stmt.where(or_(*conds))
        stmt = stmt.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc()).limit(limit)
        rows += [_app_row(e) for e in await db.scalars(stmt)]
    rows.sort(key=lambda r: r["occurred_at"] or "", reverse=True)
    return rows


@router.get("/audit/events")
async def audit_events(
    source: str = Query("all", pattern="^(all|chain|app)$"),
    property_id: UUID | None = None,
    action: str | None = None,
    actor: str | None = None,
    tx_hash: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
):
    rows = await _collect(db, user, source=source, property_id=property_id, action=action, actor=actor, tx_hash=tx_hash,
                          since=since, until=until, limit=page * page_size)
    start = (page - 1) * page_size
    return {"items": rows[start:start + page_size], "page": page, "page_size": page_size, "has_more": len(rows) > start + page_size}


@router.get("/audit/events/export.csv")
async def export_audit_csv(
    source: str = Query("all", pattern="^(all|chain|app)$"),
    property_id: UUID | None = None,
    action: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    user: AuthenticatedUser = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
):
    rows = await _collect(db, user, source=source, property_id=property_id, action=action, actor=None, tx_hash=None,
                          since=since, until=until, limit=MAX_EXPORT)
    buf = io.StringIO()
    fields = ["occurred_at", "source", "action", "contract", "property_id", "actor", "actor_user_id", "role", "tx_hash", "block_number", "details"]
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow({**r, "details": json.dumps(r["details"], default=str, sort_keys=True)})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="tokenestate-audit.csv"'})


@router.get("/chain/info")
async def chain_info(chain=Depends(get_chain), db: AsyncSession = Depends(get_db)):
    info = dict(chain.info())
    try:
        info["latest_block"] = await chain.latest_block()
        info["reachable"] = True
    except Exception:
        info["latest_block"] = None
        info["reachable"] = False
    sync = await db.get(ChainSync, chain.chain_id)
    info["indexed_block"] = sync.last_block if sync else None
    info["indexer_lag"] = (info["latest_block"] - sync.last_block) if (sync and info["latest_block"] is not None) else None
    return info


@router.get("/chain/tx/{tx_hash}")
async def chain_tx(tx_hash: str, user: AuthenticatedUser = Depends(get_current_principal), chain=Depends(get_chain),
                   db: AsyncSession = Depends(get_db)):
    details = await chain.get_transaction_details(tx_hash)
    if details is None:
        raise not_found("Transaction")
    events = [{"contract": e.contract, "event": e.event, "log_index": e.log_index, "args": e.args, "address": e.address} for e in details.events]
    attestations = [
        {"uid": e.args.get("uid"), "schema": e.args.get("schemaUID"), "url": easscan_url(chain.chain_id, e.args.get("uid") or "")}
        for e in details.events if e.event == "Attested"
    ]
    s = chain.info().get("explorer_url") if chain.chain_id in (80002, 137) else None
    return {
        "tx_hash": details.tx_hash, "status": details.status, "block_number": details.block_number,
        "block_time": datetime.fromtimestamp(details.block_time, tz=timezone.utc).isoformat() if details.block_time else None,
        "from": details.from_address, "to": details.to_address, "value_wei": str(details.value_wei),
        "gas_used": details.gas_used, "effective_gas_price": str(details.effective_gas_price) if details.effective_gas_price is not None else None,
        "chain_id": details.chain_id, "events": events, "attestations": attestations,
        "explorer_url": f"{s.rstrip('/')}/tx/{details.tx_hash}" if s else None,
    }
