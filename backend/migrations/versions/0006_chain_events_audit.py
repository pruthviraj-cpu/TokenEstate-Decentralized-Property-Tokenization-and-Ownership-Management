"""Phase 4: indexer checkpoint, chain events and application audit trail.

Revision ID: 0006_chain_events_audit
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006_chain_events_audit"
down_revision = "0005_listings_transfers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chain_sync",
        sa.Column("chain_id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("last_block", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "chain_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("contract", sa.String(40), nullable=False),
        sa.Column("event_name", sa.String(60), nullable=False),
        sa.Column("block_number", sa.BigInteger(), nullable=False),
        sa.Column("block_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tx_hash", sa.String(66), nullable=False),
        sa.Column("log_index", sa.Integer(), nullable=False),
        sa.Column("property_key", sa.String(66), nullable=True),
        sa.Column("property_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor", sa.String(42), nullable=True),
        sa.Column("args", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("chain_id", "tx_hash", "log_index", name="uq_chain_events_tx_log"),
    )
    op.create_index("ix_chain_events_property_id", "chain_events", ["property_id"])
    op.create_index("ix_chain_events_property_key", "chain_events", ["property_key"])
    op.create_index("ix_chain_events_block", "chain_events", ["chain_id", "block_number"])
    op.create_index("ix_chain_events_event_name", "chain_events", ["event_name"])

    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor_user_id", sa.String(128), nullable=True),
        sa.Column("actor_wallet", sa.String(42), nullable=True),
        sa.Column("role", sa.String(50), nullable=True),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("property_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("entity_type", sa.String(40), nullable=True),
        sa.Column("entity_id", sa.String(80), nullable=True),
        sa.Column("tx_hash", sa.String(66), nullable=True),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("ip", sa.String(64), nullable=True),
    )
    op.create_index("ix_audit_events_property_id", "audit_events", ["property_id"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_actor_user_id", "audit_events", ["actor_user_id"])
    op.create_index("ix_audit_events_occurred_at", "audit_events", ["occurred_at"])
    op.create_index("ix_properties_survey_location", "properties", ["survey_number", "district", "state"])


def downgrade() -> None:
    op.drop_index("ix_properties_survey_location", "properties")
    op.drop_table("audit_events")
    op.drop_table("chain_events")
    op.drop_table("chain_sync")
