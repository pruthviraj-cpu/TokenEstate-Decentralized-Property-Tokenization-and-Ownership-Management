import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class LienStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    RELEASED = "RELEASED"


class CaveatStatus(str, enum.Enum):
    OPEN = "OPEN"
    UPHELD = "UPHELD"
    DISMISSED = "DISMISSED"


class Lien(Base):
    __tablename__ = "liens"
    __table_args__ = (Index("ix_liens_status", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lien_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, nullable=True)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lender_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lender_wallet: Mapped[str] = mapped_column(String(42), nullable=False)
    lender_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    loan_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    reference_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    amount_inr: Mapped[float | None] = mapped_column(Numeric(20, 2), nullable=True)
    document_cid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=LienStatus.ACTIVE.value)
    register_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    release_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    attestation_uid: Mapped[str | None] = mapped_column(String(66), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Caveat(Base):
    __tablename__ = "caveats"
    __table_args__ = (Index("ix_caveats_status", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    caveat_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, nullable=True)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    filer_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    filer_wallet: Mapped[str] = mapped_column(String(42), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_cid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=CaveatStatus.OPEN.value)
    file_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    resolve_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
