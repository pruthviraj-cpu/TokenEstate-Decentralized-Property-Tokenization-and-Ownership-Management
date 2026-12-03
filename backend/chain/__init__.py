"""Chain access for the backend: `get_chain()` returns the process-wide client.

BLOCKCHAIN_SERVICE=mock    -> chain.mock.MockChain (in-memory, mirrors contract rules)
BLOCKCHAIN_SERVICE=polygon -> chain.web3_chain.Web3Chain (Hardhat localhost / Polygon Amoy)
"""
from functools import lru_cache

from core.settings import get_settings


@lru_cache
def _build_chain():
    settings = get_settings()
    if settings.blockchain_service == "polygon":
        from chain.web3_chain import Web3Chain

        return Web3Chain(settings)
    from chain.mock import MockChain

    return MockChain(chain_id=settings.polygon_chain_id)


def get_chain():
    """FastAPI dependency (override in tests with app.dependency_overrides[get_chain])."""
    return _build_chain()


def reset_chain_cache() -> None:
    _build_chain.cache_clear()
