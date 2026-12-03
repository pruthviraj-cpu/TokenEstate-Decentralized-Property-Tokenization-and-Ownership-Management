"""Database schema management at startup (Alembic)."""
import asyncio
import logging

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from core.settings import BACKEND_DIR, get_settings

log = logging.getLogger("tokenestate.migrations")
BASELINE = "0001_baseline"

# Idempotent statements the pre-Alembic lifespan applied; run before stamping a legacy DB.
LEGACY_FIXUPS = [
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS wallet_verified BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE properties ADD COLUMN IF NOT EXISTS reviewed_by_user_id VARCHAR(128), "
    "ADD COLUMN IF NOT EXISTS reviewed_by_wallet VARCHAR(42), ADD COLUMN IF NOT EXISTS review_notes TEXT, "
    "ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ",
]


def alembic_config(database_url: str | None = None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["skip_logging"] = True
    if database_url:
        cfg.attributes["database_url"] = database_url
    return cfg


def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


async def _inspect(database_url: str) -> tuple[str | None, bool, bool]:
    engine = create_async_engine(database_url, connect_args={"statement_cache_size": 0})
    try:
        async with engine.connect() as conn:
            def probe(sync_conn):
                tables = set(inspect(sync_conn).get_table_names())
                current = MigrationContext.configure(sync_conn).get_current_revision()
                return current, "users" in tables, "properties" in tables

            return await conn.run_sync(probe)
    finally:
        await engine.dispose()


async def _apply_legacy_fixups(database_url: str, has_properties: bool) -> None:
    engine = create_async_engine(database_url, connect_args={"statement_cache_size": 0})
    try:
        async with engine.begin() as conn:
            await conn.execute(text(LEGACY_FIXUPS[0]))
            if has_properties:
                await conn.execute(text(LEGACY_FIXUPS[1]))
    finally:
        await engine.dispose()


async def ensure_schema(database_url: str | None = None, *, auto_upgrade: bool | None = None) -> str:
    """Upgrade (or verify) the schema. A database created by the pre-Alembic code is
    adopted by stamping it at the baseline first. Returns the resulting revision."""
    settings = get_settings()
    url = database_url or settings.database_url
    auto = settings.auto_migrate if auto_upgrade is None else auto_upgrade
    current, has_users, has_properties = await _inspect(url)
    head = head_revision()
    cfg = alembic_config(url)

    if current is None and has_users:
        log.warning("Existing pre-Alembic database detected: stamping %s before upgrading.", BASELINE)
        await _apply_legacy_fixups(url, has_properties)
        await asyncio.to_thread(command.stamp, cfg, BASELINE)
        current = BASELINE

    if current != head:
        if not auto:
            raise RuntimeError(f"Database schema is at {current or 'empty'} but code expects {head}. Run `uv run alembic upgrade head`.")
        log.info("Upgrading database schema %s -> %s", current or "empty", head)
        await asyncio.to_thread(command.upgrade, cfg, "head")
    return head
