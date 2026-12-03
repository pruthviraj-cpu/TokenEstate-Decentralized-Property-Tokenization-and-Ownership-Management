"""Baseline: users, wallet_nonces, properties (schema as of the pre-Alembic codebase).

Revision ID: 0001_baseline
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("username", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("wallet_address", sa.String(100), nullable=False),
        sa.Column("wallet_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "wallet_nonces",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("wallet_address", sa.String(100), nullable=False),
        sa.Column("nonce", sa.String(128), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_wallet_nonces_user_id", "wallet_nonces", ["user_id"])
    op.create_index("ix_wallet_nonces_wallet_address", "wallet_nonces", ["wallet_address"])
    op.create_index("ix_wallet_nonces_nonce", "wallet_nonces", ["nonce"], unique=True)

    op.create_table(
        "properties",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("property_id", sa.String(64), nullable=False, unique=True),
        sa.Column("owner_user_id", sa.String(128), nullable=False),
        sa.Column("owner_wallet", sa.String(42), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("ownership_type", sa.String(50), nullable=False),
        sa.Column("registration_date", sa.Date(), nullable=True),
        sa.Column("government_registration_ref", sa.String(150), nullable=True),
        sa.Column("valuation_in_inr", sa.Numeric(20, 2), nullable=True),
        sa.Column("survey_number", sa.String(100), nullable=False),
        sa.Column("property_type", sa.String(50), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("district", sa.String(100), nullable=False),
        sa.Column("state", sa.String(100), nullable=False),
        sa.Column("pin_code", sa.String(10), nullable=False),
        sa.Column("area", sa.Numeric(18, 4), nullable=False),
        sa.Column("land_type", sa.String(50), nullable=False),
        sa.Column("latitude", sa.Numeric(10, 7), nullable=True),
        sa.Column("longitude", sa.Numeric(10, 7), nullable=True),
        sa.Column("metadata_hash", sa.String(66), nullable=False),
        sa.Column("blockchain_property_id", sa.String(66), nullable=False),
        sa.Column("transaction_hash", sa.String(66), nullable=True),
        sa.Column("block_number", sa.Integer(), nullable=True),
        sa.Column("contract_address", sa.String(42), nullable=True),
        sa.Column("network_chain_id", sa.Integer(), nullable=True),
        sa.Column("registration_status", sa.String(40), nullable=False),
        sa.Column("blockchain_status", sa.String(40), nullable=False),
        sa.Column("reviewed_by_user_id", sa.String(128), nullable=True),
        sa.Column("reviewed_by_wallet", sa.String(42), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    for col in ("owner_user_id", "owner_wallet", "transaction_hash", "registration_status", "blockchain_status"):
        op.create_index(f"ix_properties_{col}", "properties", [col])


def downgrade() -> None:
    op.drop_table("properties")
    op.drop_table("wallet_nonces")
    op.drop_table("users")
