"""Reusable 4-layer forensic pipeline + dual hashing + conditional IPFS pinning.

CPU-heavy work (PDF rendering, ELA, CLIP, OCR) runs in a worker thread so the event
loop keeps serving other requests.
"""
import asyncio
import io
from dataclasses import dataclass, field
from typing import Any

import pymupdf
from PIL import Image

from core.errors import bad_request
from core.settings import get_settings
from documentVerification.services.crypto_hash import compute_content_keccak256, compute_keccak256, compute_sha256
from documentVerification.services.fraud_detector import analyze_document_fraud, extract_text_with_ocr_fallback
from documentVerification.services.ipfs_service import is_mock_cid, upload_json_to_pinata, upload_to_pinata


@dataclass
class PipelineResult:
    is_authentic: bool
    risk_score: int
    verdict: str
    flags: list[str]
    layer_results: dict[str, Any]
    review_recommended: bool
    keccak256_hash: str
    content_keccak256_hash: str
    sha256_hash: str
    ipfs_cid: str | None = None
    is_mock_cid: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def report(self) -> dict[str, Any]:
        return {
            "is_authentic": self.is_authentic,
            "risk_score": self.risk_score,
            "verdict": self.verdict,
            "flags": self.flags,
            "layer_results": self.layer_results,
            "review_recommended": self.review_recommended,
        }


def validate_pdf_upload(filename: str | None, file_bytes: bytes) -> None:
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    if not filename or not filename.lower().endswith(".pdf"):
        raise bad_request("Invalid file format. Only PDF property documents are accepted.")
    if not file_bytes:
        raise bad_request("Uploaded PDF file is empty.")
    if len(file_bytes) > max_bytes:
        raise bad_request(f"PDF exceeds the {get_settings().max_upload_mb} MB upload limit.")


async def run_pipeline(
    file_bytes: bytes,
    filename: str,
    *,
    survey_number: str | None,
    owner_name: str | None,
    pin: bool,
    pin_metadata: dict[str, Any] | None = None,
) -> PipelineResult:
    try:
        fraud = await asyncio.to_thread(analyze_document_fraud, file_bytes, survey_number, owner_name)
    except ValueError as exc:
        raise bad_request(str(exc)) from exc

    result = PipelineResult(
        is_authentic=fraud["is_authentic"],
        risk_score=int(fraud["risk_score"]),
        verdict=fraud["verdict"],
        flags=list(fraud["flags"]),
        layer_results=fraud["layer_results"],
        review_recommended=bool(fraud.get("review_recommended", False)),
        keccak256_hash=compute_keccak256(file_bytes),
        content_keccak256_hash=compute_content_keccak256(fraud.get("extracted_text", "")),
        sha256_hash=compute_sha256(file_bytes),
    )
    if pin and result.is_authentic:
        cid = await asyncio.to_thread(upload_to_pinata, file_bytes, filename, pin_metadata)
        result.ipfs_cid = cid
        result.is_mock_cid = is_mock_cid(cid)
    return result


def _hash_pair_sync(file_bytes: bytes) -> tuple[str, str]:
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    pix = doc[0].get_pixmap(dpi=150)
    img = Image.open(io.BytesIO(pix.tobytes("jpeg"))).convert("RGB")
    text = extract_text_with_ocr_fallback(doc, img)
    return compute_keccak256(file_bytes), compute_content_keccak256(text["combined_text"])


async def binary_and_content_hash(file_bytes: bytes) -> tuple[str, str]:
    try:
        return await asyncio.to_thread(_hash_pair_sync, file_bytes)
    except Exception as exc:
        raise bad_request(f"Unreadable PDF: {exc}") from exc


async def pin_json(content: dict, name: str) -> str:
    return await asyncio.to_thread(upload_json_to_pinata, content, name)
