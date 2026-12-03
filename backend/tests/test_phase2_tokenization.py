"""Phase 2: officer approval, tokenization preflight, title NFT minting, listing."""
from tests.helpers import API, register, tokenized_parcel, upload, verified_parcel


async def test_preflight_and_mint(client, users, deeds, chain):
    prop = await register(client, users["owner"])
    pid = prop["id"]
    pre = (await client.get(f"{API}/properties/{pid}/tokenize/preflight", headers=users["owner"].headers)).json()
    assert pre["ready"] is False

    prop = await verified_parcel(client, users, deeds, "77/7")
    pid = prop["id"]
    assert prop["registration_status"] == "VERIFIED" and prop["attestation_uid"]
    pre = (await client.get(f"{API}/properties/{pid}/tokenize/preflight", headers=users["owner"].headers)).json()
    assert pre["ready"] is True, pre

    # only the owner may tokenize
    r = await client.post(f"{API}/properties/{pid}/tokenize", json={}, headers=users["owner2"].headers)
    assert r.status_code == 403
    r = await client.post(f"{API}/properties/{pid}/tokenize", json={}, headers=users["owner"].headers)
    assert r.status_code == 200, r.text
    tok = r.json()
    assert int(tok["token_id"]) == int(prop["blockchain_property_id"], 16)
    assert await chain.title_owner(int(tok["token_id"])) == users["owner"].wallet
    # minting twice is refused
    r = await client.post(f"{API}/properties/{pid}/tokenize", json={}, headers=users["owner"].headers)
    assert r.status_code in (400, 409)


async def test_cannot_tokenize_without_required_documents(client, users, deeds):
    prop = await register(client, users["owner"])
    r = await upload(client, users["owner"], prop["id"], "DEED", deeds["deed"])
    doc = r.json()
    await client.post(f"{API}/properties/{prop['id']}/documents/{doc['id']}/approve", json={}, headers=users["officer"].headers)
    await client.post(f"{API}/properties/{prop['id']}/approve", json={}, headers=users["officer"].headers)
    pre = (await client.get(f"{API}/properties/{prop['id']}/tokenize/preflight", headers=users["owner"].headers)).json()
    assert pre["ready"] is False
    r = await client.post(f"{API}/properties/{prop['id']}/tokenize", json={}, headers=users["owner"].headers)
    assert r.status_code in (400, 409)


async def test_listing_rules(client, users, deeds):
    prop = await verified_parcel(client, users, deeds)
    # not tokenized yet
    r = await client.post(f"{API}/properties/{prop['id']}/listing", json={"price_wei": "1000"}, headers=users["owner"].headers)
    assert r.status_code in (400, 409)
    await client.post(f"{API}/properties/{prop['id']}/tokenize", json={}, headers=users["owner"].headers)
    r = await client.post(f"{API}/properties/{prop['id']}/listing", json={"price_wei": "1000000000000000000", "price_inr": "8500000"}, headers=users["owner"].headers)
    assert r.status_code == 200, r.text
    assert r.json()["is_listed"] is True and r.json()["listing_price_wei"] == "1000000000000000000"
    market = (await client.get(f"{API}/properties?listed=true", headers=users["buyer"].headers)).json()
    assert [p["id"] for p in market["items"]] == [prop["id"]]
    r = await client.delete(f"{API}/properties/{prop['id']}/listing", headers=users["owner"].headers)
    assert r.json()["is_listed"] is False


async def test_rejected_parcel_is_revoked_on_chain(client, users, chain):
    prop = await register(client, users["owner"])
    r = await client.post(f"{API}/properties/{prop['id']}/reject", json={}, headers=users["officer"].headers)
    assert r.status_code == 400  # reason required
    r = await client.post(f"{API}/properties/{prop['id']}/reject", json={"reason": "Survey mismatch"}, headers=users["officer"].headers)
    assert r.status_code == 200 and r.json()["registration_status"] == "REJECTED"
    assert (await chain.property_status(prop["property_id"])).name == "REVOKED"
