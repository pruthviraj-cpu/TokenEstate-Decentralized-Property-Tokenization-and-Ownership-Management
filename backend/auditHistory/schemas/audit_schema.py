from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AuditEventCreate(BaseModel):
    property_id: str = Field(min_length=1, max_length=64)
    event_type: str = Field(min_length=1, max_length=64)
    actor_address: str = Field(min_length=1, max_length=64)
    role: str = Field(default="Participant", min_length=1, max_length=64)
    details: str = Field(min_length=1, max_length=2000)
    tx_hash: str | None = Field(default=None, max_length=66)
    block_number: int | None = Field(default=0, ge=0)
    contract_address: str | None = Field(default=None, max_length=42)
    chain_id: int | None = Field(default=80002)
    function_name: str | None = Field(default=None, max_length=160)
    gas_used: str | None = Field(default=None, max_length=64)
    gas_fee_matic: str | None = Field(default=None, max_length=64)
    event_logs: list[dict[str, Any]] | None = None


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_code: str
    property_id: str
    event_type: str
    actor_address: str
    actor_user_id: str | None
    role: str
    details: str
    details_hash: str
    tx_hash: str | None
    block_number: int | None
    contract_address: str | None
    chain_id: int | None
    function_name: str | None
    gas_used: str | None
    gas_fee_matic: str | None
    event_logs: list[dict[str, Any]] = []
    recorded_at: datetime


class PaginatedAuditEvents(BaseModel):
    items: list[AuditEventResponse]
    page: int
    page_size: int
    total: int


class OwnershipRecordCreate(BaseModel):
    owner_address: str = Field(min_length=42, max_length=42)
    owner_name: str | None = Field(default=None, max_length=120)
    transfer_type: str = Field(default="SALE_CONVEYANCE", min_length=1, max_length=64)
    deed_hash: str | None = Field(default=None, max_length=66)
    tx_hash: str | None = Field(default=None, max_length=66)
    block_number: int | None = Field(default=0, ge=0)
    contract_address: str | None = Field(default=None, max_length=42)
    token_id: str | None = Field(default=None, max_length=64)
    agreed_price_inr: Decimal | None = None
    agreed_price_matic: Decimal | None = None
    verified_by: str | None = Field(default=None, max_length=42)


class OwnershipRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    property_id: str
    sequence_no: int
    owner_address: str
    previous_owner_address: str | None
    owner_name: str | None
    transfer_type: str
    deed_hash: str | None
    tx_hash: str | None
    block_number: int | None
    contract_address: str | None
    token_id: str | None
    agreed_price_inr: Decimal | None
    agreed_price_matic: Decimal | None
    verified_by: str | None
    acquired_at: datetime


class PropertyTimelineResponse(BaseModel):
    property_id: str
    current_owner_address: str | None
    ownership_count: int
    event_count: int
    chain_continuity_valid: bool
    ownership_history: list[OwnershipRecordResponse]
    events: list[AuditEventResponse]


class EventHashCheckResult(BaseModel):
    event_code: str
    event_type: str
    stored_hash: str
    recomputed_hash: str
    matches: bool


class AuditVerificationResponse(BaseModel):
    property_id: str
    verified: bool
    status: str
    event_count: int
    ownership_count: int
    event_hashes_valid: bool
    ownership_chain_valid: bool
    on_chain_owner_matches: bool | None
    on_chain_owner: str | None
    recorded_current_owner: str | None
    checked_at: datetime
    event_checks: list[EventHashCheckResult]
    notes: list[str]


class TransactionDetailResponse(BaseModel):
    hash: str
    block_number: int
    timestamp: datetime
    status: str
    from_address: str
    to_address: str
    contract_address: str
    gas_used: str
    gas_fee_matic: str
    network: str
    function_name: str
    property_id: str | None = None
    event_logs: list[dict[str, Any]] = []
