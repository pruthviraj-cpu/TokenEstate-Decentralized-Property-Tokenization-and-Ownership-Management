"""Backwards-compatible alias: the Polygon adapter now lives in chain.web3_chain."""
from chain.web3_chain import Web3Chain as PolygonBlockchainService

__all__ = ["PolygonBlockchainService"]
