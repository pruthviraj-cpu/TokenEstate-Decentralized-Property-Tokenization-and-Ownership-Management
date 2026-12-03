"""Phase 1: property_documents.

Revision ID: 0003_property_documents
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_property_documents"
down_revision = "0002_fix_property_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "property_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("property_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doc_type", sa.String(32), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("keccak256_hash", sa.String(66), nullable=False),
        sa.Column("content_keccak256_hash", sa.String(66), nullable=False),
        sa.Column("sha256_hash", sa.String(64), nullable=False),
        sa.Column("ipfs_cid", sa.String(128), nullable=True),
        sa.Column("is_mock_cid", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("risk_score", sa.SmallInteger(), nullable=False),
        sa.Column("fraud_report", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("uploaded_by_user_id", sa.String(128), nullable=False),
        sa.Column("reviewed_by_user_id", sa.String(128), nullable=True),
        sa.Column("reviewed_by_wallet", sa.String(42), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("anchored_tx_hash", sa.String(66), nullable=True),
        sa.Column("anchored_block", sa.BigInteger(), nullable=True),
        sa.Column("report_cid", sa.String(128), nullable=True),
        sa.Column("attestation_uid", sa.String(66), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("property_id", "keccak256_hash", name="uq_property_documents_property_file"),
    )
    op.create_index("ix_property_documents_property_id", "property_documents", ["property_id"])
    op.create_index("ix_property_documents_content_hash", "property_documents", ["content_keccak256_hash"])
    op.create_index("ix_property_documents_status", "property_documents", ["status"])


def downgrade() -> None:
    op.drop_table("property_documents")
