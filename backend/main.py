import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

import models_registry  # noqa: F401  (registers every ORM model)
from audit.indexer import Indexer
from audit.router import router as audit_router
from authentication.models.models import seed_demo_users_if_needed
from authentication.router.router import auth_router, user_router
from chain import get_chain
from chain.types import ChainRevert
from core.errors import ApiError
from core.migrations import ensure_schema
from core.ratelimit import limiter
from core.settings import get_settings
from database import AsyncSessionLocal, engine
from documentVerification.routers.verification_router import router as document_router
from fraud.router import router as fraud_router
from liens.router import router as liens_router
from propertyRegistration.api.routers.properties import router as property_router
from propertyRegistration.core.exceptions import (
    BlockchainConnectionError,
    BlockchainTransactionError,
    BlockchainVerificationError,
    InvalidWalletError,
    PropertyAlreadyExistsError,
    PropertyNotFoundError,
    UnauthorizedRegistrationError,
    WalletNotVerifiedError,
)
from public.router import router as public_router
from transfers.router import router as transfers_router

log = logging.getLogger("tokenestate")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_for_startup()
    revision = await ensure_schema()
    log.info("Database schema at revision %s", revision)
    if settings.should_seed_demo_users:
        async with AsyncSessionLocal() as session:
            await seed_demo_users_if_needed(session)

    stop = asyncio.Event()
    task = None
    if settings.indexer_embedded:
        indexer = Indexer(get_chain(), AsyncSessionLocal, settings)
        app.state.indexer = indexer
        task = asyncio.create_task(indexer.run_forever(stop))
    try:
        yield
    finally:
        stop.set()
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        await engine.dispose()


app = FastAPI(
    title="TokenEstate API",
    version="2.0.0",
    description="Property registration, document forensics, title NFTs, escrow transfers, liens and public verification on Polygon.",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _json(status: int, detail) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail})


@app.exception_handler(ApiError)
async def _api_error(_: Request, exc: ApiError):
    return _json(exc.status_code, exc.detail)


@app.exception_handler(ChainRevert)
async def _chain_revert(_: Request, exc: ChainRevert):
    return _json(409, {"message": str(exc), "reason": exc.reason})


@app.exception_handler(BlockchainConnectionError)
async def _chain_unavailable(_: Request, exc: Exception):
    return _json(503, f"Blockchain unavailable: {exc}")


@app.exception_handler(BlockchainTransactionError)
async def _chain_tx_error(_: Request, exc: Exception):
    return _json(502, str(exc))


DOMAIN_STATUS = {
    PropertyNotFoundError: 404,
    PropertyAlreadyExistsError: 409,
    InvalidWalletError: 400,
    WalletNotVerifiedError: 403,
    UnauthorizedRegistrationError: 403,
    BlockchainVerificationError: 400,
}
for _exc, _status in DOMAIN_STATUS.items():
    app.add_exception_handler(_exc, lambda _r, e, s=_status: _json(s, str(e)))

API = "/api/v1"
for r in (document_router, auth_router, user_router, property_router, transfers_router, liens_router,
          audit_router, fraud_router, public_router):
    app.include_router(r, prefix=API)


@app.get("/")
async def health_check():
    chain = get_chain()
    info = chain.info()
    try:
        block = await chain.latest_block()
    except Exception:
        block = None
    return {"status": "online", "engine": "FastAPI + Web3", "chain_id": info.get("chain_id"), "chain_mode": info.get("mode"),
            "latest_block": block, "chain_reachable": block is not None}
