from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _wei(v: Any) -> str:
    return str(int(v))


Wei = Annotated[str, BeforeValidator(_wei)]


class TransferCreate(BaseModel):
    property_id: UUID
    tx_hash: str = Field(min_length=66, max_length=66, description="Hash of the buyer's EscrowManager.offer transaction")


class TxHashRequest(BaseModel):
    tx_hash: str | None = Field(default=None, min_length=66, max_length=66)


class CancelRequest(TxHashRequest):
    reason: str | None = Field(default=None, max_length=2000)


class ApproveTransferRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)
    wallet_signature: str | None = None
    signature_message: str | None = None


class TransferResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deal_id: int
    property_id: UUID
    property_title: str | None = None
    property_code: str | None = None
    token_id: str | None = None
    buyer_user_id: str | None
    seller_user_id: str | None
    buyer_wallet: str
    seller_wallet: str
    price_wei: Wei
    fee_wei: Wei
    price_inr: Decimal | None
    state: str
    deadline: datetime | None
    offer_tx: str | None
    accept_tx: str | None
    approve_tx: str | None
    complete_tx: str | None
    cancel_tx: str | None
    officer_user_id: str | None
    officer_wallet: str | None
    notes: str | None
    cancel_reason: str | None
    attestation_uid: str | None
    created_at: datetime
    updated_at: datetime


class WithdrawableResponse(BaseModel):
    wallet: str
    amount_wei: str
