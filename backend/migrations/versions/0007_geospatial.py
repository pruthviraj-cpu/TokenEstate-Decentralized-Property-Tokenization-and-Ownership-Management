"""Phase 6: PostGIS parcel boundaries, ULPIN (Bhu-Aadhaar) and geospatial flags.

Requires the PostGIS extension (available on Supabase and in the postgis/postgis image).

Revision ID: 0007_geospatial
"""
from alembic import op
import sqlalchemy as sa
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0007_geospatial"
down_revision = "0006_chain_events_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    available = conn.execute(sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'postgis'")).scalar()
    if not available:
        raise RuntimeError(
            "PostGIS is not available on this PostgreSQL server. Install it (e.g. use the "
            "postgis/postgis Docker image, or `create extension postgis` on Supabase) and re-run "
            "`alembic upgrade head`."
        )
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.add_column("properties", sa.Column("boundary", Geometry("POLYGON", srid=4326, spatial_index=False), nullable=True))
    op.add_column("properties", sa.Column("boundary_geojson", postgresql.JSONB(), nullable=True))
    op.add_column("properties", sa.Column("boundary_hash", sa.String(66), nullable=True))
    op.add_column("properties", sa.Column("computed_area_sqm", sa.Numeric(18, 2), nullable=True))
    op.add_column("properties", sa.Column("ulpin", sa.String(14), nullable=True))
    op.add_column("properties", sa.Column("ulpin_history", postgresql.JSONB(), nullable=True))
    op.add_column("properties", sa.Column("geo_flags", postgresql.JSONB(), nullable=True))
    op.execute("CREATE INDEX ix_properties_boundary ON properties USING GIST (boundary)")
    op.create_index("ix_properties_ulpin", "properties", ["ulpin"])


def downgrade() -> None:
    op.drop_index("ix_properties_ulpin", "properties")
    op.execute("DROP INDEX IF EXISTS ix_properties_boundary")
    for col in ("geo_flags", "ulpin_history", "ulpin", "computed_area_sqm", "boundary_hash", "boundary_geojson", "boundary"):
        op.drop_column("properties", col)
