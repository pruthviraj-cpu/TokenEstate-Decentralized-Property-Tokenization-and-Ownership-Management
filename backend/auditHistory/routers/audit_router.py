from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from auditHistory.schemas.audit_schema import (
    AuditEventCreate,
    AuditEventResponse,
    AuditVerificationResponse,
    OwnershipRecordCreate,
    OwnershipRecordResponse,
    PaginatedAuditEvents,
    PropertyTimelineResponse,
    TransactionDetailResponse,
)
from auditHistory.services.audit_service import AuditHistoryService
from database import get_db
from propertyRegistration.api.dependencies import (
    AuthenticatedUser,
    get_blockchain_service,
    get_current_user,
    require_property_roles,
)

router = APIRouter(prefix="/audit", tags=["Audit & Ownership History"])


def get_audit_service(
    db: AsyncSession = Depends(get_db),
    blockchain=Depends(get_blockchain_service),
) -> AuditHistoryService:
    return AuditHistoryService(db=db, blockchain=blockchain)


@router.get("/events", response_model=PaginatedAuditEvents)
async def list_audit_events(
    property_id: str | None = Query(None),
    event_type: str | None = Query(None),
    actor_address: str | None = Query(None),
    search: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: AuthenticatedUser = Depends(
        require_property_roles("admin", "officer", "registrar", "auditor")
    ),
    service: AuditHistoryService = Depends(get_audit_service),
):
    items, total = await service.list_events(
        property_id=property_id,
        event_type=event_type,
        actor_address=actor_address,
        search=search,
        page=page,
        page_size=page_size,
    )
    return PaginatedAuditEvents(
        items=items, page=page, page_size=page_size, total=total
    )


@router.post("/events", response_model=AuditEventResponse, status_code=201)
async def create_audit_event(
    payload: AuditEventCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    service: AuditHistoryService = Depends(get_audit_service),
):
    return await service.record_event(payload, actor_user_id=user.user_id)


@router.get(
    "/properties/{property_id}/timeline",
    response_model=PropertyTimelineResponse,
)
async def get_property_timeline(
    property_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    service: AuditHistoryService = Depends(get_audit_service),
):
    return await service.get_property_timeline(property_id)


@router.get(
    "/properties/{property_id}/ownership-history",
    response_model=list[OwnershipRecordResponse],
)
async def get_property_ownership_history(
    property_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    service: AuditHistoryService = Depends(get_audit_service),
):
    return await service.get_ownership_history(property_id)


@router.post(
    "/properties/{property_id}/ownership-history",
    response_model=OwnershipRecordResponse,
    status_code=201,
)
async def append_ownership_history(
    property_id: str,
    payload: OwnershipRecordCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    service: AuditHistoryService = Depends(get_audit_service),
):
    return await service.record_ownership_transition(
        property_id, payload, actor_user_id=user.user_id
    )


@router.get(
    "/properties/{property_id}/verify",
    response_model=AuditVerificationResponse,
)
async def verify_property_audit(
    property_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    service: AuditHistoryService = Depends(get_audit_service),
):
    return await service.verify_property_audit_trail(property_id)


@router.get("/transactions", response_model=list[TransactionDetailResponse])
async def list_transactions(
    limit: int = Query(50, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_user),
    service: AuditHistoryService = Depends(get_audit_service),
):
    return await service.list_transactions(limit=limit)


@router.get("/transactions/{tx_hash}", response_model=TransactionDetailResponse)
async def get_transaction_details(
    tx_hash: str,
    user: AuthenticatedUser = Depends(get_current_user),
    service: AuditHistoryService = Depends(get_audit_service),
):
    tx = await service.get_transaction_by_hash(tx_hash)
    if not tx:
        raise HTTPException(
            status_code=404,
            detail=f"No transaction matching hash '{tx_hash}' found in audit ledger.",
        )
    return tx
