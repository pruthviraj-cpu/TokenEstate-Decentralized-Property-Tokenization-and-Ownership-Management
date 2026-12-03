"""Phase 4: chain indexer (idempotent, drives DB state), audit trail, tx lookup,
fraud intelligence, stats and public verification."""
from sqlalchemy import func, select

from audit.indexer import Indexer
from audit.models import ChainEventRecord
from core.settings import get_settings
from database import AsyncSessionLocal
from propertyRegistration.models.property import Property
from tests.helpers import API, register, tokenized_parcel, upload


async def _count_events():
    async with AsyncSessionLocal() as db:
        return await db.scalar(select(func.count()).select_from(ChainEventRecord))


async def test_indexer_is_idempotent_and_applies_chain_state(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    indexer = Indexer(chain, AsyncSessionLocal, get_settings())
    stored = await indexer.catch_up()
    assert stored > 0
    assert await _count_events() == stored

    # a fresh indexer rewinds by the reorg depth and must not duplicate anything
    again = Indexer(chain, AsyncSessionLocal, get_settings())
    assert await again.catch_up() == 0
    assert await _count_events() == stored

    # a sale that happens only on-chain (API never told) is applied by the indexer
    deal_tx = chain.user_offer(users["buyer"].wallet, prop["property_id"], 5 * 10**17)
    deal_id = (await chain.get_receipt_events(deal_tx))[0].args["dealId"]
    chain.user_accept(users["owner"].wallet, deal_id)
    await chain.approve_deal(deal_id)
    await chain.complete_deal(deal_id)
    await again.catch_up()
    async with AsyncSessionLocal() as db:
        p = await db.get(Property, __import__("uuid").UUID(prop["id"]))
        assert p.owner_wallet == users["buyer"].wallet
    transfers = (await client.get(f"{API}/transfers?state=COMPLETED", headers=users["officer"].headers)).json()
    assert len(transfers) == 1 and transfers[0]["deal_id"] == deal_id

    status = await again.status()
    assert status["last_block"] == status["head"]


async def test_audit_trail_merges_chain_and_app_events(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    await Indexer(chain, AsyncSessionLocal, get_settings()).catch_up()

    r = await client.get(f"{API}/audit/events?property_id={prop['id']}", headers=users["officer"].headers)
    items = r.json()["items"]
    actions = {i["action"] for i in items}
    assert {"PropertyRegistered", "DocumentAnchored", "PropertyStatusChanged", "TitleMinted"} <= actions
    assert {"PROPERTY_APPROVED", "DOCUMENT_APPROVED", "PROPERTY_TOKENIZED"} & actions
    assert {i["source"] for i in items} == {"chain", "app"}

    # owners see their own parcel; strangers see nothing of it
    own = (await client.get(f"{API}/audit/events?property_id={prop['id']}", headers=users["owner"].headers)).json()["items"]
    assert own
    other = (await client.get(f"{API}/audit/events?property_id={prop['id']}", headers=users["owner2"].headers)).json()["items"]
    assert other == []

    csv = await client.get(f"{API}/audit/events/export.csv?property_id={prop['id']}", headers=users["officer"].headers)
    assert csv.status_code == 200 and csv.text.startswith("occurred_at,source,action")
    assert "TitleMinted" in csv.text

    page = (await client.get(f"{API}/audit/events?page_size=2", headers=users["officer"].headers)).json()
    assert len(page["items"]) == 2 and page["has_more"] is True


async def test_chain_info_and_tx_lookup(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    info = (await client.get(f"{API}/chain/info")).json()
    assert info["chain_id"] == 31337 and info["reachable"] is True and "EscrowManager" in info["contracts"]
    r = await client.get(f"{API}/chain/tx/{prop['mint_tx_hash']}", headers=users["owner"].headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert any(e["event"] == "TitleMinted" for e in body["events"])
    assert (await client.get(f"{API}/chain/tx/0x{'ab' * 32}", headers=users["owner"].headers)).status_code == 404


async def test_fraud_signals(client, users, deeds):
    a = await register(client, users["owner"], "55/5")
    b = await register(client, users["owner2"], "55/5")  # same survey number, different owner
    r = await upload(client, users["owner"], a["id"], "DEED", deeds["deed"])
    assert r.status_code == 201
    r = await upload(client, users["owner2"], b["id"], "DEED", deeds["deed"])  # same file on another parcel
    assert r.status_code == 201
    r = await upload(client, users["owner2"], b["id"], "TAX_RECEIPT", deeds["canva"])
    assert r.status_code == 201

    assert (await client.get(f"{API}/fraud/overview", headers=users["owner"].headers)).status_code == 403
    overview = (await client.get(f"{API}/fraud/overview", headers=users["officer"].headers)).json()
    assert {"DUPLICATE_SURVEY", "REUSED_DOCUMENT", "FORGED_DOCUMENT"} <= set(overview["by_type"])
    detail = (await client.get(f"{API}/fraud/properties/{b['id']}", headers=users["auditor"].headers)).json()
    assert detail["risk_score"] >= 80


async def test_stats(client, users, deeds):
    await tokenized_parcel(client, users, deeds)
    s = (await client.get(f"{API}/stats", headers=users["owner"].headers)).json()
    assert s["properties"]["total"] == 1 and s["properties"]["tokenized"] == 1
    assert s["documents"]["by_status"]["VERIFIED"] == 2


async def test_public_verification(client, users, deeds):
    prop = await tokenized_parcel(client, users, deeds)
    r = await client.get(f"{API}/public/properties/{prop['id']}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["on_chain"]["status"] == "VERIFIED" and body["on_chain"]["metadata_verified"] is True
    assert body["on_chain"]["owner_matches"] is True
    assert "…" in body["owner"] and users["owner"].wallet not in str(body)
    assert len(body["documents"]) == 2 and body["title_nft"]["token_id"]
    by_code = await client.get(f"{API}/public/properties/{prop['property_id']}")
    assert by_code.json()["id"] == prop["id"]
    assert (await client.get(f"{API}/public/properties/PROP-NOPE")).status_code == 404
