import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from authentication.models.models import User
from authentication.services.dependencies import AuthenticatedUser, require_principal_roles
from chain import get_chain
from core.errors import bad_request, not_found
from database import get_db
from documentVerification.schemas.document_schema import FraudReport, TamperCheckResponse, VerificationResponse
from documentVerification.services.pipeline import binary_and_content_hash, run_pipeline, validate_pdf_upload
from propertyRegistration.models.document import PropertyDocument
from propertyRegistration.models.property import Property

router = APIRouter(prefix="/documents", tags=["Document Verification & Forensics"])

FORENSIC_ROLES = ("officer", "registrar", "verifier", "auditor")


@router.get("/engine-status")
def get_engine_status():
    """Diagnostic endpoint to verify loaded AI models and external gateways."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    pinata_jwt = os.getenv("PINATA_JWT", "").strip()
    light = os.getenv("FORENSICS_LIGHT", "").strip().lower() in {"1", "true", "yes"}
    return {
        "status": "operational",
        "forensic_layers": {
            "layer_1_metadata": "PyMuPDF Header & Timestamp Inspector",
            "layer_2_pixel_ela": "Pillow + NumPy Error Level Analysis (90% JPEG Resave)",
            "layer_3a_local_vision": "Disabled (FORENSICS_LIGHT)" if light else "openai/clip-vit-base-patch32 (Zero-Shot Vision)",
            "layer_3b_deep_vision": "gemini-2.5-flash" if gemini_key.startswith("AIza") and not light else "Disabled (No valid GEMINI_API_KEY)",
            "layer_4_ocr_engine": "Hybrid PyMuPDF Digital Stream + RapidOCR (ONNX)",
        },
        "ipfs_gateway": "Pinata Cloud Connected" if pinata_jwt else "Local Deterministic Mock CID Fallback",
    }


async def _owner_name(db: AsyncSession, prop: Property) -> str | None:
    if not str(prop.owner_user_id).isdigit():
        return None
    user = await db.scalar(select(User).where(User.id == int(prop.owner_user_id)))
    return user.full_name if user else None


@router.post("/verify-and-hash", response_model=VerificationResponse)
async def verify_and_hash_document(
    property_id: Optional[uuid.UUID] = Form(None, description="Registered property UUID; when given, expected survey/owner come from the record and authentic files are pinned"),
    doc_type: str = Form("DEED", description="Document category: DEED, SEVEN_TWELVE, TAX_RECEIPT, SURVEY_MAP, ENCUMBRANCE, MUTATION"),
    survey_number: Optional[str] = Form(None, description="Expected Survey Number (ignored when property_id is given)"),
    owner_name: Optional[str] = Form(None, description="Expected Owner Name (ignored when property_id is given)"),
    file: UploadFile = File(..., description="PDF property document to inspect"),
    user: AuthenticatedUser = Depends(require_principal_roles(*FORENSIC_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Officer dry-run of the 4-layer forensic pipeline with dual Keccak-256 hashing.

    To store a document against a parcel use POST /properties/{id}/documents instead."""
    file_bytes = await file.read()
    validate_pdf_upload(file.filename, file_bytes)

    pin = False
    if property_id is not None:
        prop = await db.get(Property, property_id)
        if not prop:
            raise not_found("Property")
        survey_number = prop.survey_number
        owner_name = await _owner_name(db, prop)
        pin = True

    result = await run_pipeline(
        file_bytes, file.filename, survey_number=survey_number, owner_name=owner_name, pin=pin,
        pin_metadata={"propertyId": str(property_id), "docType": doc_type} if pin else None,
    )
    return VerificationResponse(
        status="PASSED_VERIFIED" if result.is_authentic else "REJECTED_FRAUD_DETECTED",
        property_id=str(property_id) if property_id else None,
        doc_type=doc_type,
        keccak256_hash=result.keccak256_hash,
        content_keccak256_hash=result.content_keccak256_hash,
        sha256_hash=result.sha256_hash,
        ipfs_cid=result.ipfs_cid,
        fraud_report=FraudReport(**result.report()),
    )


@router.post("/tamper-check", response_model=TamperCheckResponse)
async def verify_tamper_status(
    file: UploadFile = File(..., description="PDF file to verify"),
    onchain_hash: Optional[str] = Form(None, description="0x-prefixed Keccak-256 hash to compare against"),
    property_id: Optional[uuid.UUID] = Form(None, description="Property UUID (with document_id) to compare against a stored document"),
    document_id: Optional[uuid.UUID] = Form(None, description="Stored document UUID"),
    db: AsyncSession = Depends(get_db),
    chain=Depends(get_chain),
):
    """Zero-trust public tamper check. Compares an uploaded PDF against either a supplied
    hash or a stored (and possibly on-chain anchored) document, using both the raw binary
    hash and the normalised content hash."""
    file_bytes = await file.read()
    validate_pdf_upload(file.filename, file_bytes)

    ref_binary = ref_content = None
    doc_status = None
    anchored = None
    doc: PropertyDocument | None = None
    if document_id is not None:
        doc = await db.get(PropertyDocument, document_id)
        if not doc or (property_id is not None and doc.property_id != property_id):
            raise not_found("Document")
        ref_binary, ref_content, doc_status = doc.keccak256_hash, doc.content_keccak256_hash, doc.status
        prop = await db.get(Property, doc.property_id)
        anchored = await chain.is_document_anchored(prop.property_id, doc.keccak256_hash)
    elif onchain_hash:
        ref_binary = ref_content = onchain_hash.strip()
    else:
        raise bad_request("Provide onchain_hash, or document_id (optionally with property_id).")

    calc_binary, calc_content = await binary_and_content_hash(file_bytes)
    is_binary = calc_binary.lower() == ref_binary.lower()
    is_content = calc_content.lower() == ref_content.lower()

    if is_binary:
        verdict = "100% AUTHENTIC: Exact Binary & Cryptographic Match with the reference record."
    elif is_content:
        verdict = "CONTENT MATCH ONLY: Legal text is identical, but file metadata/compression was modified."
    else:
        verdict = "TAMPERED / MISMATCH: Document bytes and legal content do not match the reference record!"
    if doc is not None and doc_status in {"REVOKED", "REJECTED", "FRAUD_DETECTED"}:
        verdict += f" Note: the reference document's status is {doc_status}."

    return TamperCheckResponse(
        is_binary_match=is_binary,
        is_content_match=is_content,
        calculated_binary_hash=calc_binary,
        calculated_content_hash=calc_content,
        onchain_hash=onchain_hash.strip() if onchain_hash else None,
        reference_binary_hash=ref_binary,
        reference_content_hash=ref_content,
        document_id=str(document_id) if document_id else None,
        document_status=doc_status,
        anchored_on_chain=anchored,
        verdict=verdict,
    )
