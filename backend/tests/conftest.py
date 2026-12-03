"""Test harness: a dedicated PostgreSQL+PostGIS database (`tokenestate_test`), Alembic
migrations, a fresh in-memory MockChain per test and JWT-authenticated users per role.

Set TEST_DATABASE_URL to point elsewhere. Tests marked `chain` need a Hardhat node
(`npx hardhat node` + deploy) and run only with RUN_CHAIN_TESTS=1.
"""
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:55432/tokenestate_test")
os.environ.update(
    DATABASE_URL=TEST_DB_URL,
    APP_ENV="test",
    BLOCKCHAIN_SERVICE="mock",
    FORENSICS_LIGHT="true",
    INDEXER_EMBEDDED="false",
    SEED_DEMO_USERS="false",
    PINATA_JWT="",
    GEMINI_API_KEY="",
    POLYGON_CHAIN_ID="31337",
)

import asyncpg  # noqa: E402
import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import text  # noqa: E402


def _create_database() -> None:
    from sqlalchemy.engine import make_url

    url = make_url(TEST_DB_URL)

    async def run():
        conn = await asyncpg.connect(user=url.username, password=url.password, host=url.host, port=url.port, database="postgres")
        try:
            if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database):
                await conn.execute(f'CREATE DATABASE "{url.database}"')
        finally:
            await conn.close()

    asyncio.run(run())


_create_database()

from chain import get_chain  # noqa: E402
from chain.mock import MockChain  # noqa: E402
from core.migrations import ensure_schema  # noqa: E402
from database import AsyncSessionLocal, Base, engine  # noqa: E402
import models_registry  # noqa: E402,F401
from main import app  # noqa: E402
from authentication.models.models import User  # noqa: E402
from authentication.services.jwt_handler import create_access_token, hash_password  # noqa: E402

WALLETS = {
    "admin": "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
    "officer": "0x90F79bf6EB2c4f870365E785982E1f101E93b906",
    "registrar": "0x9965507D1a55bcC2695C58ba16FB37d819B0A4dc",
    "owner": "0x70997970C51812dc3A010C7d01b50e0d17dc79C8",
    "buyer": "0x3C44CdDDB6a900fa2b585dd299e03d12FA4293BC",
    "lender": "0x15d34AAf54267DB7D7c367839AAf71A00a2C6A65",
    "owner2": "0x976EA74026E726554dB657fA54763abd0C3a0aa9",
    "auditor": "0x14dC79964da2C08b23698B3D3cc7Ca32193d9955",
    "verifier": "0x23618e81E3f5cdF7f54C3d65f7FBc0aBf5B21E8f",
}
ROLE_OF = {"owner2": "owner"}
from web3 import Web3  # noqa: E402

WALLETS = {k: Web3.to_checksum_address(v) for k, v in WALLETS.items()}


@pytest.fixture(scope="session", autouse=True)
def _schema():
    asyncio.run(ensure_schema(TEST_DB_URL, auto_upgrade=True))
    yield


@pytest_asyncio.fixture(autouse=True)
async def _clean_db():
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def chain() -> MockChain:
    mock = MockChain(chain_id=31337)
    app.dependency_overrides[get_chain] = lambda: mock
    yield mock
    app.dependency_overrides.pop(get_chain, None)


@pytest_asyncio.fixture
async def client(chain):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


class Actor:
    def __init__(self, user: User, token: str):
        self.user = user
        self.id = user.id
        self.wallet = user.wallet_address
        self.role = user.role
        self.headers = {"Authorization": f"Bearer {token}"}


async def make_user(name: str, role: str | None = None, wallet: str | None = "default", verified: bool = True) -> Actor:
    role = role or ROLE_OF.get(name, name)
    wallet = WALLETS.get(name, "") if wallet == "default" else (wallet or "")
    async with AsyncSessionLocal() as db:
        user = User(username=name, email=f"{name}@test.local", hashed_password=hash_password("password123"), full_name=name.title(),
                    role=role, wallet_address=wallet, wallet_verified=bool(wallet) and verified, is_active=True)
        db.add(user)
        await db.commit()
        await db.refresh(user)
    token = create_access_token({"sub": user.email, "user_id": user.id, "role": user.role, "wallet_address": user.wallet_address or ""})
    return Actor(user, token)


@pytest_asyncio.fixture
async def users() -> dict[str, Actor]:
    return {name: await make_user(name) for name in WALLETS}


# ---------------------------------------------------------------- synthetic deeds

@pytest.fixture(scope="session")
def deeds() -> dict[str, bytes]:
    import generate_deed as g

    dates = ("D:20260915101500+05'30'", "D:20260915101500+05'30'")
    return {
        "deed": g.build_digital_pdf(g.DEEDS["genuine_digital"], "TokenEstate Test Generator", "Synthetic Deed Writer", *dates),
        "seven_twelve": g.build_digital_pdf(g.DEEDS["genuine_scan"], "TokenEstate Test Generator", "Synthetic Deed Writer", *dates),
        "tax": g.build_digital_pdf(g.DEEDS["fake_tamper"], "TokenEstate Test Generator", "Synthetic Deed Writer", *dates),
        "canva": g.build_digital_pdf(g.DEEDS["fake_canva"], "Canva", "Canva", "D:20260601090000+05'30'", "D:20260918183000+05'30'"),
    }


def pytest_collection_modifyitems(config, items):
    if os.environ.get("RUN_CHAIN_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="needs a Hardhat node; set RUN_CHAIN_TESTS=1")
    for item in items:
        if "chain" in item.keywords:
            item.add_marker(skip)
