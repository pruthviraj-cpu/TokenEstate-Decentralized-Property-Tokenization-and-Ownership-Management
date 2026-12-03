from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field

from documentVerification.services.ipfs_service import build_gateway_url


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    property_id: UUID
    doc_type: str
    file_name: str
    file_size: int
    keccak256_hash: str
    content_keccak256_hash: str
    sha256_hash: str
    ipfs_cid: str | None
    is_mock_cid: bool
    risk_score: int
    fraud_report: dict[str, Any]
    status: str
    uploaded_by_user_id: str
    reviewed_by_user_id: str | None = None
    reviewed_by_wallet: str | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    anchored_tx_hash: str | None = None
    anchored_block: int | None = None
    report_cid: str | None = None
    attestation_uid: str | None = None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def ipfs_url(self) -> str | None:
        if not self.ipfs_cid or self.is_mock_cid:
            return None
        return build_gateway_url(self.ipfs_cid)


class DocumentReviewRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)
    reason: str | None = Field(default=None, max_length=2000)
    wallet_signature: str | None = None
    signature_message: str | None = None
