import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, SmallInteger, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


class DocumentStatus(str, enum.Enum):
    PENDING_REVIEW = "PENDING_REVIEW"
    FRAUD_DETECTED = "FRAUD_DETECTED"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"


class PropertyDocument(Base):
    __tablename__ = "property_documents"
    __table_args__ = (
        UniqueConstraint("property_id", "keccak256_hash", name="uq_property_documents_property_file"),
        Index("ix_property_documents_content_hash", "content_keccak256_hash"),
        Index("ix_property_documents_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    keccak256_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    content_keccak256_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ipfs_cid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_mock_cid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    risk_score: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    fraud_report: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    uploaded_by_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_by_wallet: Mapped[str | None] = mapped_column(String(42), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    anchored_tx_hash: Mapped[str | None] = mapped_column(String(66), nullable=True)
    anchored_block: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    report_cid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attestation_uid: Mapped[str | None] = mapped_column(String(66), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    property = relationship("Property", back_populates="documents")
