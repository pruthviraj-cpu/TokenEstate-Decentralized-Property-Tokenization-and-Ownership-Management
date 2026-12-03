"""Phase 7: liens (mortgages) and caveats (disputes).

Revision ID: 0008_liens_caveats
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0008_liens_caveats"
down_revision = "0007_geospatial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "liens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("lien_id", sa.BigInteger(), nullable=True, unique=True),
        sa.Column("property_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lender_user_id", sa.String(128), nullable=True),
        sa.Column("lender_wallet", sa.String(42), nullable=False),
        sa.Column("lender_name", sa.String(200), nullable=True),
        sa.Column("loan_reference", sa.String(200), nullable=False),
        sa.Column("reference_hash", sa.String(66), nullable=False),
        sa.Column("amount_inr", sa.Numeric(20, 2), nullable=True),
        sa.Column("document_cid", sa.String(128), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("register_tx", sa.String(66), nullable=True),
        sa.Column("release_tx", sa.String(66), nullable=True),
        sa.Column("attestation_uid", sa.String(66), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_liens_property_id", "liens", ["property_id"])
    op.create_index("ix_liens_status", "liens", ["status"])
    op.create_table(
        "caveats",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("caveat_id", sa.BigInteger(), nullable=True, unique=True),
        sa.Column("property_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filer_user_id", sa.String(128), nullable=True),
        sa.Column("filer_wallet", sa.String(42), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_cid", sa.String(128), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("file_tx", sa.String(66), nullable=True),
        sa.Column("resolve_tx", sa.String(66), nullable=True),
        sa.Column("resolved_by_user_id", sa.String(128), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_caveats_property_id", "caveats", ["property_id"])
    op.create_index("ix_caveats_status", "caveats", ["status"])


def downgrade() -> None:
    op.drop_table("caveats")
    op.drop_table("liens")
