from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from propertyRegistration.api.dependencies import (
    AuthenticatedUser,
    get_current_user,
    get_document_service,
    get_property_service,
    get_tokenization_service,
    require_property_roles,
)
from propertyRegistration.core.exceptions import (
    BlockchainTransactionError,
    BlockchainVerificationError,
    InvalidWalletError,
    PropertyAlreadyExistsError,
    PropertyNotFoundError,
    UnauthorizedRegistrationError,
    WalletNotVerifiedError,
)
from chain.types import ChainRevert
from propertyRegistration.schemas.document import DocumentResponse, DocumentReviewRequest
from propertyRegistration.schemas.property import (
    BlockchainDetailsResponse,
    ConfirmTransactionRequest,
    ListingRequest,
    PaginatedProperties,
    PropertyAdjudicationRequest,
    PropertyRegistrationRequest,
    PropertyResponse,
    TokenizeRequest,
    TokenizeResponse,
    VerificationResponse,
)
from propertyRegistration.services.document_service import DocumentService, TokenizationService
from propertyRegistration.services.property_service import PropertyService

router = APIRouter(prefix="/properties", tags=["Property Registration"])

INSTITUTIONAL = ("officer", "registrar")


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, PropertyNotFoundError):
        return HTTPException(404, str(exc))
    if isinstance(exc, PropertyAlreadyExistsError):
        return HTTPException(409, str(exc))
    if isinstance(exc, (UnauthorizedRegistrationError, WalletNotVerifiedError)):
        return HTTPException(403, str(exc))
    if isinstance(exc, ChainRevert):
        return HTTPException(409, {"message": str(exc), "reason": exc.reason})
    return HTTPException(400, str(exc))


DOMAIN_ERRORS = (
    PropertyNotFoundError, PropertyAlreadyExistsError, InvalidWalletError, WalletNotVerifiedError,
    UnauthorizedRegistrationError, BlockchainTransactionError,
)


# ---------------------------------------------------------------- registration & reads

@router.post("", response_model=PropertyResponse, status_code=201)
async def register_property(
    payload: PropertyRegistrationRequest,
    user: AuthenticatedUser = Depends(require_property_roles("owner")),
    service: PropertyService = Depends(get_property_service),
):
    try:
        return await service.with_encumbrance(await service.register_property(user, payload))
    except DOMAIN_ERRORS as exc:
        raise _http(exc) from exc


@router.get("", response_model=PaginatedProperties)
async def list_properties(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    mine: bool = Query(False, description="Filter only properties owned by current user"),
    status: str | None = Query(None, description="Filter by registration or blockchain status"),
    search: str | None = Query(None, description="Search term for title, survey_number, city"),
    listed: bool | None = Query(None, description="Marketplace: only properties listed for sale"),
    user: AuthenticatedUser = Depends(get_current_user),
    service: PropertyService = Depends(get_property_service),
):
    items, total = await service.list_properties(user=user, page=page, page_size=page_size, mine=mine, status=status, search=search, listed=listed)
    for item in items:
        await service.with_encumbrance(item)
    return PaginatedProperties(items=items, page=page, page_size=page_size, total=total)


@router.get("/{property_id}", response_model=PropertyResponse)
async def get_property(property_id: UUID, user: AuthenticatedUser = Depends(get_current_user), service: PropertyService = Depends(get_property_service)):
    try:
        return await service.with_encumbrance(await service.get_property(property_id, user))
    except PropertyNotFoundError as exc:
        raise _http(exc) from exc


@router.get("/{property_id}/blockchain", response_model=BlockchainDetailsResponse)
async def get_blockchain_details(property_id: UUID, user: AuthenticatedUser = Depends(get_current_user), service: PropertyService = Depends(get_property_service)):
    try:
        record, chain = await service.get_blockchain_details(property_id, user)
    except PropertyNotFoundError as exc:
        raise _http(exc) from exc
    return BlockchainDetailsResponse(
        property_id=record.property_id, blockchain_property_id=record.blockchain_property_id,
        owner=chain.owner, metadata_hash=chain.metadata_hash, transaction_hash=record.transaction_hash,
        block_number=record.block_number, contract_address=record.contract_address,
        chain_id=record.network_chain_id, registration_status=record.registration_status,
    )


@router.get("/{property_id}/verify", response_model=VerificationResponse)
async def verify_property(property_id: UUID, user: AuthenticatedUser = Depends(require_property_roles(*INSTITUTIONAL)), service: PropertyService = Depends(get_property_service)):
    try:
        database_hash, on_chain_hash, verified = await service.verify_property(property_id, user)
    except PropertyNotFoundError as exc:
        raise _http(exc) from exc
    except BlockchainVerificationError as exc:
        raise HTTPException(502, "Blockchain verification failed") from exc
    return VerificationResponse(verified=verified, database_hash=database_hash, on_chain_hash=on_chain_hash, status="VERIFIED" if verified else "VERIFICATION_FAILED")


@router.post("/{property_id}/confirm", response_model=PropertyResponse)
async def confirm_property_transaction(
    property_id: UUID, payload: ConfirmTransactionRequest,
    user: AuthenticatedUser = Depends(require_property_roles("owner")), service: PropertyService = Depends(get_property_service),
):
    try:
        return await service.confirm_transaction(property_id, payload.tx_hash, user)
    except DOMAIN_ERRORS as exc:
        raise _http(exc) from exc


# ---------------------------------------------------------------- adjudication

@router.post("/{property_id}/approve", response_model=PropertyResponse)
async def approve_property(
    property_id: UUID, payload: PropertyAdjudicationRequest,
    user: AuthenticatedUser = Depends(require_property_roles(*INSTITUTIONAL)), service: PropertyService = Depends(get_property_service),
):
    try:
        return await service.adjudicate_property(property_id, user, approve=True, note_or_reason=payload.notes,
                                                 wallet_signature=payload.wallet_signature, signature_message=payload.signature_message)
    except DOMAIN_ERRORS as exc:
        raise _http(exc) from exc


@router.post("/{property_id}/reject", response_model=PropertyResponse)
async def reject_property(
    property_id: UUID, payload: PropertyAdjudicationRequest,
    user: AuthenticatedUser = Depends(require_property_roles(*INSTITUTIONAL)), service: PropertyService = Depends(get_property_service),
):
    try:
        return await service.adjudicate_property(property_id, user, approve=False, note_or_reason=payload.reason or payload.notes,
                                                 wallet_signature=payload.wallet_signature, signature_message=payload.signature_message)
    except DOMAIN_ERRORS as exc:
        raise _http(exc) from exc


# ---------------------------------------------------------------- documents (Phase 1)

@router.post("/{property_id}/documents", response_model=DocumentResponse, status_code=201)
async def upload_document(
    property_id: UUID,
    doc_type: str = Form(..., description="DEED, SEVEN_TWELVE, TAX_RECEIPT, SURVEY_MAP, ENCUMBRANCE, MUTATION, OTHER"),
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(require_property_roles("owner", *INSTITUTIONAL)),
    service: DocumentService = Depends(get_document_service),
):
    return await service.upload(property_id, user, await file.read(), file.filename or "", doc_type)


@router.get("/{property_id}/documents", response_model=list[DocumentResponse])
async def list_documents(property_id: UUID, user: AuthenticatedUser = Depends(get_current_user), service: DocumentService = Depends(get_document_service)):
    return await service.list(property_id)


@router.get("/{property_id}/documents/{document_id}", response_model=DocumentResponse)
async def get_document(property_id: UUID, document_id: UUID, user: AuthenticatedUser = Depends(get_current_user), service: DocumentService = Depends(get_document_service)):
    return await service.get(property_id, document_id)


@router.post("/{property_id}/documents/{document_id}/approve", response_model=DocumentResponse)
async def approve_document(
    property_id: UUID, document_id: UUID, payload: DocumentReviewRequest,
    user: AuthenticatedUser = Depends(require_property_roles(*INSTITUTIONAL)), service: DocumentService = Depends(get_document_service),
):
    try:
        return await service.approve(property_id, document_id, user, notes=payload.notes, signature=payload.wallet_signature, message=payload.signature_message)
    except (WalletNotVerifiedError, InvalidWalletError) as exc:
        raise _http(exc) from exc


@router.post("/{property_id}/documents/{document_id}/reject", response_model=DocumentResponse)
async def reject_document(
    property_id: UUID, document_id: UUID, payload: DocumentReviewRequest,
    user: AuthenticatedUser = Depends(require_property_roles(*INSTITUTIONAL)), service: DocumentService = Depends(get_document_service),
):
    try:
        return await service.reject(property_id, document_id, user, reason=payload.reason or payload.notes, signature=payload.wallet_signature, message=payload.signature_message)
    except (WalletNotVerifiedError, InvalidWalletError) as exc:
        raise _http(exc) from exc


@router.post("/{property_id}/documents/{document_id}/revoke", response_model=DocumentResponse)
async def revoke_document(
    property_id: UUID, document_id: UUID, payload: DocumentReviewRequest,
    user: AuthenticatedUser = Depends(require_property_roles(*INSTITUTIONAL)), service: DocumentService = Depends(get_document_service),
):
    try:
        return await service.revoke(property_id, document_id, user, reason=payload.reason or payload.notes, signature=payload.wallet_signature, message=payload.signature_message)
    except (WalletNotVerifiedError, InvalidWalletError) as exc:
        raise _http(exc) from exc


# ---------------------------------------------------------------- tokenization (Phase 2)

@router.get("/{property_id}/tokenize/preflight")
async def tokenize_preflight(property_id: UUID, user: AuthenticatedUser = Depends(get_current_user),
                             property_service: PropertyService = Depends(get_property_service),
                             service: TokenizationService = Depends(get_tokenization_service)):
    try:
        record = await property_service.get_property(property_id, user)
    except PropertyNotFoundError as exc:
        raise _http(exc) from exc
    return await service.preflight(record)


@router.post("/{property_id}/tokenize", response_model=TokenizeResponse)
async def tokenize_property(
    property_id: UUID, payload: TokenizeRequest | None = None,
    user: AuthenticatedUser = Depends(require_property_roles("owner")), service: TokenizationService = Depends(get_tokenization_service),
):
    payload = payload or TokenizeRequest()
    try:
        return await service.tokenize(property_id, user, signature=payload.wallet_signature, message=payload.signature_message)
    except (WalletNotVerifiedError, InvalidWalletError) as exc:
        raise _http(exc) from exc


# ---------------------------------------------------------------- marketplace listing (Phase 3)

@router.post("/{property_id}/listing", response_model=PropertyResponse)
async def list_for_sale(property_id: UUID, payload: ListingRequest, user: AuthenticatedUser = Depends(require_property_roles("owner", "buyer")),
                        service: PropertyService = Depends(get_property_service)):
    try:
        return await service.with_encumbrance(await service.set_listing(property_id, user, int(payload.price_wei), payload.price_inr))
    except PropertyNotFoundError as exc:
        raise _http(exc) from exc


@router.delete("/{property_id}/listing", response_model=PropertyResponse)
async def unlist(property_id: UUID, user: AuthenticatedUser = Depends(require_property_roles("owner", "buyer")), service: PropertyService = Depends(get_property_service)):
    try:
        return await service.with_encumbrance(await service.clear_listing(property_id, user))
    except PropertyNotFoundError as exc:
        raise _http(exc) from exc


@router.post("/{property_id}/transfer", response_model=PropertyResponse)
async def resync_ownership(property_id: UUID, user: AuthenticatedUser = Depends(require_property_roles("admin")), service: PropertyService = Depends(get_property_service)):
    """Admin reconciliation: re-read owner/status from the on-chain registry. Ownership itself
    changes only through EscrowManager (see /transfers) and is applied by the event indexer."""
    try:
        return await service.with_encumbrance(await service.resync_from_chain(property_id, user))
    except PropertyNotFoundError as exc:
        raise _http(exc) from exc
