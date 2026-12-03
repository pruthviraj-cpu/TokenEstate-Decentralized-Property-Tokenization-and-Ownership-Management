"""Phase 2: on-chain verification, attestation and title-NFT columns on properties.

Revision ID: 0004_tokenization
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_tokenization"
down_revision = "0003_property_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("properties", sa.Column("verify_tx_hash", sa.String(66), nullable=True))
    op.add_column("properties", sa.Column("attestation_uid", sa.String(66), nullable=True))
    op.add_column("properties", sa.Column("token_id", sa.String(80), nullable=True))
    op.add_column("properties", sa.Column("token_contract", sa.String(42), nullable=True))
    op.add_column("properties", sa.Column("mint_tx_hash", sa.String(66), nullable=True))
    op.add_column("properties", sa.Column("token_uri", sa.Text(), nullable=True))
    op.add_column("properties", sa.Column("tokenized_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_properties_blockchain_property_id", "properties", ["blockchain_property_id"])


def downgrade() -> None:
    op.drop_index("ix_properties_blockchain_property_id", "properties")
    for col in ("tokenized_at", "token_uri", "mint_tx_hash", "token_contract", "token_id", "attestation_uid", "verify_tx_hash"):
        op.drop_column("properties", col)
