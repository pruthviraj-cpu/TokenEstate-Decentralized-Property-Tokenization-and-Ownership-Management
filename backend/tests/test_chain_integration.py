"""End-to-end against a real Hardhat node with the deployed contracts (Web3Chain).

    cd contracts && npx hardhat node                     # terminal 1
    npx hardhat run scripts/deploy.ts --network localhost
    RUN_CHAIN_TESTS=1 uv run pytest -m chain             # backend
"""
import os

import pytest
from web3 import Web3

from audit.indexer import Indexer
from chain import get_chain
from chain.types import property_key
from core.settings import Settings
from database import AsyncSessionLocal
from main import app
from tests.helpers import API, tokenized_parcel

pytestmark = pytest.mark.chain

RPC = os.environ.get("CHAIN_TEST_RPC", "http://127.0.0.1:8545")
KEYS = {  # well-known Hardhat development accounts (never use on a real network)
    "relayer": "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80",
    "owner": "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d",
    "buyer": "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a",
}


@pytest.fixture
def chain():
    from chain.web3_chain import Web3Chain

    settings = Settings(blockchain_service="polygon", polygon_rpc_url=RPC, polygon_chain_id=31337,
                        registrar_private_key=KEYS["relayer"], indexer_confirmations=0)
    real = Web3Chain(settings)
    app.dependency_overrides[get_chain] = lambda: real
    yield real
    app.dependency_overrides.pop(get_chain, None)


def _send(chain, key: str, contract: str, fn_name: str, *args, value: int = 0) -> str:
    w3 = chain.w3
    acct = w3.eth.account.from_key(KEYS[key])
    fn = getattr(chain.contracts[contract].functions, fn_name)(*args)
    tx = fn.build_transaction({"from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address, "pending"), "value": value, "chainId": 31337})
    signed = acct.sign_transaction(tx)
    h = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(h)
    assert receipt.status == 1
    return Web3.to_hex(h)


async def test_full_lifecycle_on_hardhat(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds, survey=f"HH/{os.getpid()}")
    key = property_key(prop["property_id"])
    assert await chain.title_owner(int(prop["token_id"])) == users["owner"].wallet

    price = 10**17
    fee, total = chain.contracts["EscrowManager"].functions.quote(price).call()
    offer_tx = _send(chain, "buyer", "EscrowManager", "offer", Web3.to_bytes(hexstr=key), price, value=total)
    r = await client.post(f"{API}/transfers", json={"property_id": prop["id"], "tx_hash": offer_tx}, headers=users["buyer"].headers)
    assert r.status_code == 201, r.text
    t = r.json()
    accept_tx = _send(chain, "owner", "EscrowManager", "accept", t["deal_id"])
    r = await client.post(f"{API}/transfers/{t['id']}/accept", json={"tx_hash": accept_tx}, headers=users["owner"].headers)
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/transfers/{t['id']}/approve", json={"notes": "ok"}, headers=users["officer"].headers)
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/transfers/{t['id']}/complete", json={}, headers=users["buyer"].headers)
    assert r.status_code == 200, r.text
    assert await chain.title_owner(int(prop["token_id"])) == users["buyer"].wallet
    assert (await chain.property_owner(prop["property_id"])) == users["buyer"].wallet

    stored = await Indexer(chain, AsyncSessionLocal, chain.settings).catch_up()
    assert stored > 0
    r = await client.get(f"{API}/chain/tx/{offer_tx}", headers=users["buyer"].headers)
    assert any(e["event"] == "DealOffered" for e in r.json()["events"])
