from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LienCreate(BaseModel):
    property_id: UUID
    loan_reference: str = Field(..., min_length=3, max_length=200)
    lender_name: str | None = Field(None, max_length=200)
    amount_inr: Decimal | None = Field(None, gt=0)
    document_cid: str | None = Field(None, max_length=128)


class CaveatCreate(BaseModel):
    property_id: UUID
    reason: str = Field(..., min_length=10, max_length=4000)
    evidence_cid: str | None = Field(None, max_length=128)


class CaveatResolve(BaseModel):
    upheld: bool
    notes: str | None = Field(None, max_length=4000)


class LienResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    lien_id: int | None
    property_id: UUID
    lender_user_id: str | None
    lender_wallet: str
    lender_name: str | None
    loan_reference: str
    reference_hash: str
    amount_inr: Decimal | None
    document_cid: str | None
    status: str
    register_tx: str | None
    release_tx: str | None
    attestation_uid: str | None
    created_at: datetime
    released_at: datetime | None


class CaveatResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    caveat_id: int | None
    property_id: UUID
    filer_user_id: str | None
    filer_wallet: str
    reason: str
    evidence_cid: str | None
    status: str
    file_tx: str | None
    resolve_tx: str | None
    resolved_by_user_id: str | None
    resolution_notes: str | None
    created_at: datetime
    resolved_at: datetime | None


class EncumbranceResponse(BaseModel):
    property_id: UUID
    status: str
    on_chain_encumbered: bool | None
    liens: list[LienResponse]
    caveats: list[CaveatResponse]
