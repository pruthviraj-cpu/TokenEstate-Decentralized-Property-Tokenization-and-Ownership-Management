from uuid import UUID

from fastapi import APIRouter, Depends, Query

from authentication.services.dependencies import AuthenticatedUser, get_current_principal, require_principal_roles
from chain import get_chain
from database import get_db
from propertyRegistration.api.dependencies import get_wallet_verifier
from transfers.models import Transfer
from transfers.schemas import ApproveTransferRequest, CancelRequest, TransferCreate, TransferResponse, TxHashRequest, WithdrawableResponse
from transfers.service import TransferService

router = APIRouter(prefix="/transfers", tags=["Escrow Transfers"])


def get_transfer_service(db=Depends(get_db), chain=Depends(get_chain), verifier=Depends(get_wallet_verifier)) -> TransferService:
    return TransferService(db, chain, verifier)


def _out(t: Transfer) -> TransferResponse:
    resp = TransferResponse.model_validate(t)
    if t.property is not None:
        resp.property_title = t.property.title
        resp.property_code = t.property.property_id
        resp.token_id = t.property.token_id
    return resp


@router.post("", response_model=TransferResponse, status_code=201)
async def create_transfer(payload: TransferCreate, user: AuthenticatedUser = Depends(require_principal_roles("buyer", "owner")),
                          service: TransferService = Depends(get_transfer_service)):
    """Record a buyer's on-chain escrow offer (the backend verifies the DealOffered event)."""
    return _out(await service.create(user, payload.property_id, payload.tx_hash))


@router.get("", response_model=list[TransferResponse])
async def list_transfers(
    role: str | None = Query(None, pattern="^(buyer|seller)$"),
    state: str | None = Query(None),
    property_id: UUID | None = Query(None),
    user: AuthenticatedUser = Depends(get_current_principal),
    service: TransferService = Depends(get_transfer_service),
):
    return [_out(t) for t in await service.list(user, as_role=role, state=state, property_id=property_id)]


@router.get("/withdrawable", response_model=WithdrawableResponse)
async def withdrawable(user: AuthenticatedUser = Depends(get_current_principal), chain=Depends(get_chain)):
    wallet = user.wallet_address or "0x0000000000000000000000000000000000000000"
    return WithdrawableResponse(wallet=wallet, amount_wei=str(await chain.pending_withdrawal(wallet)))


@router.get("/{transfer_id}", response_model=TransferResponse)
async def get_transfer(transfer_id: UUID, user: AuthenticatedUser = Depends(get_current_principal), service: TransferService = Depends(get_transfer_service)):
    return _out(await service.get(transfer_id, user))


@router.post("/{transfer_id}/accept", response_model=TransferResponse)
async def accept_transfer(transfer_id: UUID, payload: TxHashRequest, user: AuthenticatedUser = Depends(get_current_principal),
                          service: TransferService = Depends(get_transfer_service)):
    return _out(await service.accept(transfer_id, user, payload.tx_hash))


@router.post("/{transfer_id}/approve", response_model=TransferResponse)
async def approve_transfer(transfer_id: UUID, payload: ApproveTransferRequest, user: AuthenticatedUser = Depends(require_principal_roles("officer", "registrar")),
                           service: TransferService = Depends(get_transfer_service)):
    return _out(await service.approve(transfer_id, user, notes=payload.notes, signature=payload.wallet_signature, message=payload.signature_message))


@router.post("/{transfer_id}/complete", response_model=TransferResponse)
async def complete_transfer(transfer_id: UUID, payload: TxHashRequest | None = None, user: AuthenticatedUser = Depends(get_current_principal),
                            service: TransferService = Depends(get_transfer_service)):
    return _out(await service.complete(transfer_id, user, payload.tx_hash if payload else None))


@router.post("/{transfer_id}/cancel", response_model=TransferResponse)
async def cancel_transfer(transfer_id: UUID, payload: CancelRequest, user: AuthenticatedUser = Depends(get_current_principal),
                          service: TransferService = Depends(get_transfer_service)):
    return _out(await service.cancel(transfer_id, user, payload.tx_hash, payload.reason))


@router.post("/{transfer_id}/expire", response_model=TransferResponse)
async def expire_transfer(transfer_id: UUID, user: AuthenticatedUser = Depends(get_current_principal), service: TransferService = Depends(get_transfer_service)):
    return _out(await service.expire(transfer_id, user))


@router.post("/{transfer_id}/sync", response_model=TransferResponse)
async def sync_transfer(transfer_id: UUID, user: AuthenticatedUser = Depends(get_current_principal), service: TransferService = Depends(get_transfer_service)):
    return _out(await service.sync(transfer_id, user))
