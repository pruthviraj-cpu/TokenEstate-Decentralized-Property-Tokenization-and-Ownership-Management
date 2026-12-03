"""Recompute properties.blockchain_property_id.

The pre-Alembic code built it as "0x" + keccak.hex()[2:], but web3 v7+ HexBytes.hex()
has no 0x prefix, so the first byte of the hash was dropped. Recompute it correctly.

Revision ID: 0002_fix_property_keys
"""
from alembic import op
import sqlalchemy as sa
from web3 import Web3

revision = "0002_fix_property_keys"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, property_id, blockchain_property_id FROM properties")).fetchall()
    for row_id, property_id, current in rows:
        correct = Web3.to_hex(Web3.keccak(text=property_id))
        if current != correct:
            conn.execute(
                sa.text("UPDATE properties SET blockchain_property_id = :k WHERE id = :id"),
                {"k": correct, "id": row_id},
            )


def downgrade() -> None:
    pass
