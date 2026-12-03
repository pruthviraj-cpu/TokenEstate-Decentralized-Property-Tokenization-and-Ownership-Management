"""Phase 3: marketplace listings and escrow transfers.

Revision ID: 0005_listings_transfers
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_listings_transfers"
down_revision = "0004_tokenization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("properties", sa.Column("is_listed", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("properties", sa.Column("listing_price_wei", sa.Numeric(78, 0), nullable=True))
    op.add_column("properties", sa.Column("listing_price_inr", sa.Numeric(20, 2), nullable=True))
    op.add_column("properties", sa.Column("listed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_properties_is_listed", "properties", ["is_listed"])

    op.create_table(
        "transfers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("deal_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("property_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("buyer_user_id", sa.String(128), nullable=True),
        sa.Column("seller_user_id", sa.String(128), nullable=True),
        sa.Column("buyer_wallet", sa.String(42), nullable=False),
        sa.Column("seller_wallet", sa.String(42), nullable=False),
        sa.Column("price_wei", sa.Numeric(78, 0), nullable=False),
        sa.Column("fee_wei", sa.Numeric(78, 0), nullable=False),
        sa.Column("price_inr", sa.Numeric(20, 2), nullable=True),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("offer_tx", sa.String(66), nullable=True),
        sa.Column("accept_tx", sa.String(66), nullable=True),
        sa.Column("approve_tx", sa.String(66), nullable=True),
        sa.Column("complete_tx", sa.String(66), nullable=True),
        sa.Column("cancel_tx", sa.String(66), nullable=True),
        sa.Column("officer_user_id", sa.String(128), nullable=True),
        sa.Column("officer_wallet", sa.String(42), nullable=True),
        sa.Column("officer_signature", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("attestation_uid", sa.String(66), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_transfers_property_id", "transfers", ["property_id"])
    op.create_index("ix_transfers_state", "transfers", ["state"])
    op.create_index("ix_transfers_buyer_wallet", "transfers", ["buyer_wallet"])
    op.create_index("ix_transfers_seller_wallet", "transfers", ["seller_wallet"])


def downgrade() -> None:
    op.drop_table("transfers")
    op.drop_index("ix_properties_is_listed", "properties")
    for col in ("listed_at", "listing_price_inr", "listing_price_wei", "is_listed"):
        op.drop_column("properties", col)
