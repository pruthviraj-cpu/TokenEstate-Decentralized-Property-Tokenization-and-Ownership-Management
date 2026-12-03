"""Phase 1: documents attached to parcels, forensics, officer review, on-chain anchoring."""
from tests.helpers import API, register, upload


async def test_upload_review_anchor_flow(client, users, deeds, chain):
    prop = await register(client, users["owner"])
    pid = prop["id"]
    r = await upload(client, users["owner"], pid, "DEED", deeds["deed"], "deed.pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "PENDING_REVIEW"
    assert doc["keccak256_hash"].startswith("0x") and len(doc["keccak256_hash"]) == 66
    assert doc["fraud_report"]

    # duplicate file on the same parcel
    r = await upload(client, users["owner"], pid, "DEED", deeds["deed"], "again.pdf")
    assert r.status_code == 409

    # owners cannot approve; officers can
    url = f"{API}/properties/{pid}/documents/{doc['id']}/approve"
    assert (await client.post(url, json={}, headers=users["owner"].headers)).status_code == 403
    r = await client.post(url, json={"notes": "matches registry"}, headers=users["officer"].headers)
    assert r.status_code == 200, r.text
    approved = r.json()
    assert approved["status"] == "VERIFIED" and approved["anchored_tx_hash"]
    assert await chain.is_document_anchored(prop["property_id"], doc["keccak256_hash"])
    assert approved["attestation_uid"]

    # the public tamper check recognises the anchored file
    r = await client.post(f"{API}/documents/tamper-check", data={"document_id": doc["id"], "property_id": pid},
                          files={"file": ("deed.pdf", deeds["deed"], "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["anchored_on_chain"] is True

    # revoke
    r = await client.post(f"{API}/properties/{pid}/documents/{doc['id']}/revoke", json={"reason": "superseded deed"}, headers=users["officer"].headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "REVOKED"
    assert not await chain.is_document_anchored(prop["property_id"], doc["keccak256_hash"])


async def test_stranger_cannot_upload_or_read(client, users, deeds):
    prop = await register(client, users["owner"])
    r = await upload(client, users["owner2"], prop["id"], "DEED", deeds["deed"])
    assert r.status_code == 403


async def test_invalid_uploads(client, users, deeds):
    prop = await register(client, users["owner"])
    r = await upload(client, users["owner"], prop["id"], "PASSPORT", deeds["deed"])
    assert r.status_code in (400, 422)
    r = await upload(client, users["owner"], prop["id"], "DEED", b"not a pdf at all")
    assert r.status_code in (400, 415, 422)


async def test_canva_edited_deed_flagged(client, users, deeds):
    prop = await register(client, users["owner"])
    r = await upload(client, users["owner"], prop["id"], "DEED", deeds["canva"], "canva.pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "FRAUD_DETECTED"
    # a flagged document cannot be anchored
    r = await client.post(f"{API}/properties/{prop['id']}/documents/{doc['id']}/approve", json={}, headers=users["officer"].headers)
    assert r.status_code in (400, 409)
    r = await client.post(f"{API}/properties/{prop['id']}/documents/{doc['id']}/reject", json={"reason": "forged"}, headers=users["officer"].headers)
    assert r.status_code == 200 and r.json()["status"] == "REJECTED"
