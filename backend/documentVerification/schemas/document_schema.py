from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class FraudReport(BaseModel):
    is_authentic: bool
    risk_score: int = Field(..., description="Cumulative fraud score from 0 (clean) to 100 (high fraud risk)")
    verdict: str = Field(..., description="AUTHENTIC or FRAUD_DETECTED")
    flags: List[str] = Field(default_factory=list, description="List of forensic anomalies triggered")
    layer_results: Dict[str, Any] = Field(..., description="Detailed breakdown of all 4 forensic layers")
    review_recommended: bool = False


class VerificationResponse(BaseModel):
    status: str = Field(..., description="PASSED_VERIFIED or REJECTED_FRAUD_DETECTED")
    property_id: Optional[str] = Field(None, description="Property UUID when the check was run against a registered parcel")
    doc_type: str
    keccak256_hash: str = Field(..., description="0x-prefixed bytes32 hash of the raw PDF binary bytes")
    content_keccak256_hash: str = Field(..., description="0x-prefixed bytes32 hash of normalized OCR/digital text")
    sha256_hash: str = Field(..., description="Standard SHA-256 file checksum")
    ipfs_cid: Optional[str] = Field(None, description="IPFS CID (only when pinned: authentic + property_id given)")
    fraud_report: FraudReport


class TamperCheckResponse(BaseModel):
    is_binary_match: bool = Field(..., description="True if raw file bytes & metadata are 100% identical")
    is_content_match: Optional[bool] = Field(None, description="True if normalized text matches the reference content hash")
    calculated_binary_hash: str
    calculated_content_hash: str
    onchain_hash: Optional[str] = None
    reference_binary_hash: Optional[str] = None
    reference_content_hash: Optional[str] = None
    document_id: Optional[str] = None
    document_status: Optional[str] = None
    anchored_on_chain: Optional[bool] = None
    verdict: str
