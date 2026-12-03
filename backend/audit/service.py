"""Application audit trail. Services call `record(...)` inside their own transaction."""
import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from audit.models import AuditEvent


def _client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None


def record(
    db: AsyncSession,
    action: str,
    *,
    actor: Any = None,
    property_id: uuid.UUID | str | None = None,
    entity_type: str | None = None,
    entity_id: Any = None,
    tx_hash: str | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> AuditEvent:
    """Adds an audit row to the session (the caller commits). `actor` may be an
    AuthenticatedUser, an ORM User, or None for system actions."""
    if isinstance(property_id, str):
        property_id = uuid.UUID(property_id)
    event = AuditEvent(
        action=action,
        actor_user_id=str(getattr(actor, "user_id", None) or getattr(actor, "id", "") or "") or None,
        actor_wallet=(getattr(actor, "wallet_address", None) or None),
        role=getattr(actor, "role", None),
        property_id=property_id,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        tx_hash=tx_hash,
        details=details or {},
        ip=_client_ip(request),
    )
    db.add(event)
    return event
