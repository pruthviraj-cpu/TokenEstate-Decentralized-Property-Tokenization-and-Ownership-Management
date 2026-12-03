"""Phase 3: escrow-backed transfers (buyer offers from their wallet, seller accepts,
officer approves through the relayer, completion conveys the title)."""
from tests.helpers import API, tokenized_parcel

PRICE = 10**18


async def _offer(client, users, chain, prop):
    tx = chain.user_offer(users["buyer"].wallet, prop["property_id"], PRICE)
    r = await client.post(f"{API}/transfers", json={"property_id": prop["id"], "tx_hash": tx}, headers=users["buyer"].headers)
    assert r.status_code == 201, r.text
    return r.json()


async def test_full_escrow_transfer(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    await client.post(f"{API}/properties/{prop['id']}/listing", json={"price_wei": str(PRICE)}, headers=users["owner"].headers)
    t = await _offer(client, users, chain, prop)
    assert t["state"] == "OFFERED" and t["price_wei"] == str(PRICE) and t["fee_wei"] == str(PRICE // 100)
    assert t["property_title"] == prop["title"]

    # registering the same offer twice is idempotent
    again = await client.post(f"{API}/transfers", json={"property_id": prop["id"], "tx_hash": t["offer_tx"]}, headers=users["buyer"].headers)
    assert again.json()["id"] == t["id"]

    # buyer cannot accept; seller accepts with their own tx
    tx = chain.user_accept(users["owner"].wallet, t["deal_id"])
    r = await client.post(f"{API}/transfers/{t['id']}/accept", json={"tx_hash": tx}, headers=users["buyer"].headers)
    assert r.status_code == 403
    r = await client.post(f"{API}/transfers/{t['id']}/accept", json={"tx_hash": tx}, headers=users["owner"].headers)
    assert r.status_code == 200 and r.json()["state"] == "ACCEPTED"

    # only institutional roles approve
    r = await client.post(f"{API}/transfers/{t['id']}/approve", json={}, headers=users["buyer"].headers)
    assert r.status_code == 403
    r = await client.post(f"{API}/transfers/{t['id']}/approve", json={"notes": "stamp duty paid"}, headers=users["officer"].headers)
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "APPROVED" and r.json()["attestation_uid"]

    r = await client.post(f"{API}/transfers/{t['id']}/complete", json={}, headers=users["buyer"].headers)
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "COMPLETED"

    after = (await client.get(f"{API}/properties/{prop['id']}", headers=users["buyer"].headers)).json()
    assert after["owner_wallet"] == users["buyer"].wallet
    assert after["owner_user_id"] == str(users["buyer"].id)
    assert after["is_listed"] is False
    assert await chain.title_owner(int(prop["token_id"])) == users["buyer"].wallet
    assert await chain.property_owner(prop["property_id"]) == users["buyer"].wallet

    w = (await client.get(f"{API}/transfers/withdrawable", headers=users["owner"].headers)).json()
    assert w["amount_wei"] == str(PRICE)

    # listings: seller sees it as seller, buyer as buyer, a stranger sees nothing
    assert len((await client.get(f"{API}/transfers?role=seller", headers=users["owner"].headers)).json()) == 1
    assert len((await client.get(f"{API}/transfers", headers=users["owner2"].headers)).json()) == 0
    assert (await client.get(f"{API}/transfers/{t['id']}", headers=users["owner2"].headers)).status_code == 403
    assert len((await client.get(f"{API}/transfers?state=COMPLETED", headers=users["officer"].headers)).json()) == 1


async def test_offer_must_come_from_callers_wallet(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    tx = chain.user_offer(users["owner2"].wallet, prop["property_id"], PRICE)
    r = await client.post(f"{API}/transfers", json={"property_id": prop["id"], "tx_hash": tx}, headers=users["buyer"].headers)
    assert r.status_code == 403


async def test_cancel_and_expire(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    t = await _offer(client, users, chain, prop)
    # a party must cancel from their wallet
    r = await client.post(f"{API}/transfers/{t['id']}/cancel", json={}, headers=users["buyer"].headers)
    assert r.status_code == 400
    tx = chain.user_cancel(users["buyer"].wallet, t["deal_id"])
    r = await client.post(f"{API}/transfers/{t['id']}/cancel", json={"tx_hash": tx, "reason": "changed mind"}, headers=users["buyer"].headers)
    assert r.status_code == 200 and r.json()["state"] == "CANCELLED"
    assert (await client.get(f"{API}/transfers/withdrawable", headers=users["buyer"].headers)).json()["amount_wei"] == str(PRICE + PRICE // 100)

    t2 = await _offer(client, users, chain, prop)
    r = await client.post(f"{API}/transfers/{t2['id']}/expire", json={}, headers=users["buyer"].headers)
    assert r.status_code == 409 and r.json()["detail"]["reason"] == "DealNotExpired"
    chain.time_offset += 15 * 24 * 3600
    r = await client.post(f"{API}/transfers/{t2['id']}/expire", headers=users["buyer"].headers)
    assert r.status_code == 200 and r.json()["state"] == "EXPIRED"


async def test_officer_can_cancel_approved_deal(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    t = await _offer(client, users, chain, prop)
    await client.post(f"{API}/transfers/{t['id']}/accept", json={"tx_hash": chain.user_accept(users["owner"].wallet, t["deal_id"])}, headers=users["owner"].headers)
    await client.post(f"{API}/transfers/{t['id']}/approve", json={}, headers=users["officer"].headers)
    r = await client.post(f"{API}/transfers/{t['id']}/cancel", json={"reason": "court order"}, headers=users["officer"].headers)
    assert r.status_code == 200 and r.json()["state"] == "CANCELLED"


async def test_sync_reconciles_with_chain(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    t = await _offer(client, users, chain, prop)
    chain.user_accept(users["owner"].wallet, t["deal_id"])  # never reported to the API
    r = await client.post(f"{API}/transfers/{t['id']}/sync", headers=users["buyer"].headers)
    assert r.status_code == 200 and r.json()["state"] == "ACCEPTED"
