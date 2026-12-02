import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class AuditEventRecord(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_property_id", "property_id"),
        Index("ix_audit_events_event_type", "event_type"),
        Index("ix_audit_events_actor_address", "actor_address"),
        Index("ix_audit_events_tx_hash", "tx_hash"),
        Index("ix_audit_events_recorded_at", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    property_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_address: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    role: Mapped[str] = mapped_column(String(64), nullable=False, default="Participant")
    details: Mapped[str] = mapped_column(Text, nullable=False)
    details_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    tx_hash: Mapped[str | None] = mapped_column(String(66), nullable=True)
    block_number: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)
    contract_address: Mapped[str | None] = mapped_column(String(42), nullable=True)
    chain_id: Mapped[int | None] = mapped_column(Integer, nullable=True, default=80002)
    function_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    gas_used: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gas_fee_matic: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_logs_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OwnershipHistoryRecord(Base):
    __tablename__ = "ownership_history"
    __table_args__ = (
        Index("ix_ownership_history_property_id", "property_id"),
        Index("ix_ownership_history_owner_address", "owner_address"),
        Index("ix_ownership_history_property_seq", "property_id", "sequence_no"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    property_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_address: Mapped[str] = mapped_column(String(42), nullable=False)
    previous_owner_address: Mapped[str | None] = mapped_column(String(42), nullable=True)
    owner_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    transfer_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="INITIAL_REGISTRATION"
    )
    deed_hash: Mapped[str | None] = mapped_column(String(66), nullable=True)
    tx_hash: Mapped[str | None] = mapped_column(String(66), nullable=True)
    block_number: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)
    contract_address: Mapped[str | None] = mapped_column(String(42), nullable=True)
    token_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agreed_price_inr: Mapped[float | None] = mapped_column(Numeric(20, 2), nullable=True)
    agreed_price_matic: Mapped[float | None] = mapped_column(Numeric(20, 4), nullable=True)
    verified_by: Mapped[str | None] = mapped_column(String(42), nullable=True)
    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
