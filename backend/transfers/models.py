import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


class TransferState(str, enum.Enum):
    """Mirrors EscrowManager.State (except NONE)."""

    OFFERED = "OFFERED"
    ACCEPTED = "ACCEPTED"
    APPROVED = "APPROVED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


OPEN_STATES = {TransferState.OFFERED.value, TransferState.ACCEPTED.value, TransferState.APPROVED.value}


class Transfer(Base):
    __tablename__ = "transfers"
    __table_args__ = (
        Index("ix_transfers_state", "state"),
        Index("ix_transfers_buyer_wallet", "buyer_wallet"),
        Index("ix_transfers_seller_wallet", "seller_wallet"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("properties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    buyer_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    seller_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    buyer_wallet: Mapped[str] = mapped_column(String(42), nullable=False)
    seller_wallet: Mapped[str] = mapped_column(String(42), nullable=False)
    price_wei: Mapped[int] = mapped_column(Numeric(78, 0), nullable=False)
    fee_wei: Mapped[int] = mapped_column(Numeric(78, 0), nullable=False)
    price_inr: Mapped[float | None] = mapped_column(Numeric(20, 2), nullable=True)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    offer_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    accept_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    approve_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    complete_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    cancel_tx: Mapped[str | None] = mapped_column(String(66), nullable=True)
    officer_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    officer_wallet: Mapped[str | None] = mapped_column(String(42), nullable=True)
    officer_signature: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    attestation_uid: Mapped[str | None] = mapped_column(String(66), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    property = relationship("Property", lazy="joined")
