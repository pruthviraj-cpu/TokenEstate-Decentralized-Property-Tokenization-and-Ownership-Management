"""Phase 6 (parcel geometry), Phase 7 (liens & caveats) and Phase 8 (EAS attestations)."""
from chain.attestations import schema_uid
from tests.helpers import API, STEP, parcel, register, square, tokenized_parcel

# ------------------------------------------------------------------ Phase 6: geospatial


async def test_boundary_hash_area_and_overlap(client, users):
    a = await register(client, users["owner"], "1/A", boundary_geojson=square(), ulpin="MH12AB34CD56EF")
    assert a["boundary_hash"].startswith("0x") and float(a["computed_area_sqm"]) > 900
    assert a["ulpin"] == "MH12AB34CD56EF"

    # 50% overlap with an existing parcel -> 409 listing the conflict
    r = await client.post(f"{API}/properties", json=parcel("2/B", boundary_geojson=square(dx=STEP / 2)), headers=users["owner2"].headers)
    assert r.status_code == 409, r.text
    assert "conflicts" in r.json()["detail"]

    # sliver overlap within tolerance is accepted but flagged
    b = await register(client, users["owner2"], "3/C", boundary_geojson=square(dx=STEP * 0.99))
    assert any(f["type"] == "MINOR_OVERLAP" for f in b["geo_flags"])

    # declared 1200 sqft (~111 m2) vs ~1000 m2 mapped -> area mismatch flag on b and a
    assert any(f["type"] == "AREA_MISMATCH" for f in a["geo_flags"])

    fc = (await client.get(f"{API}/public/parcels?bbox=73.73,18.58,73.75,18.60")).json()
    assert {f["properties"]["id"] for f in fc["features"]} == {a["id"], b["id"]}


async def test_invalid_boundaries_rejected(client, users):
    bowtie = {"type": "Polygon", "coordinates": [[[73.0, 18.0], [73.001, 18.001], [73.001, 18.0], [73.0, 18.001], [73.0, 18.0]]]}
    r = await client.post(f"{API}/properties", json=parcel("9/9", boundary_geojson=bowtie), headers=users["owner"].headers)
    assert r.status_code == 400 and "Invalid parcel boundary" in r.text
    openring = {"type": "Polygon", "coordinates": [[[73.0, 18.0], [73.001, 18.0], [73.001, 18.001], [73.0, 18.001]]]}
    r = await client.post(f"{API}/properties", json=parcel("9/8", boundary_geojson=openring), headers=users["owner"].headers)
    assert r.status_code == 400
    r = await client.post(f"{API}/properties", json=parcel("9/7", ulpin="short"), headers=users["owner"].headers)
    assert r.status_code == 422


# ------------------------------------------------------------------ Phase 7: liens & caveats


async def test_lien_freezes_and_release_unfreezes(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    await client.post(f"{API}/properties/{prop['id']}/listing", json={"price_wei": "1000"}, headers=users["owner"].headers)

    body = {"property_id": prop["id"], "loan_reference": "HL-2026-0042", "amount_inr": "5000000"}
    assert (await client.post(f"{API}/liens", json=body, headers=users["owner"].headers)).status_code == 403
    r = await client.post(f"{API}/liens", json=body, headers=users["lender"].headers)
    assert r.status_code == 201, r.text
    lien = r.json()
    assert lien["status"] == "ACTIVE" and lien["lien_id"] == 1
    assert (await client.post(f"{API}/liens", json=body, headers=users["lender"].headers)).status_code == 409

    p = (await client.get(f"{API}/properties/{prop['id']}", headers=users["owner"].headers)).json()
    assert p["registration_status"] == "FROZEN" and p["is_listed"] is False
    assert p["encumbrance"]["status"] == "ENCUMBERED"
    # frozen parcels cannot be listed or sold
    r = await client.post(f"{API}/properties/{prop['id']}/listing", json={"price_wei": "1000"}, headers=users["owner"].headers)
    assert r.status_code in (400, 409)

    enc = (await client.get(f"{API}/properties/{prop['id']}/encumbrance", headers=users["buyer"].headers)).json()
    assert enc["on_chain_encumbered"] is True and len(enc["liens"]) == 1

    # another lender cannot release it
    from tests.conftest import make_user
    other = await make_user("lender2", role="lender", wallet="0xa0Ee7A142d267C1f36714E4a8F75612F20a79720")
    assert (await client.post(f"{API}/liens/{lien['id']}/release", headers=other.headers)).status_code == 403
    r = await client.post(f"{API}/liens/{lien['id']}/release", headers=users["lender"].headers)
    assert r.status_code == 200 and r.json()["status"] == "RELEASED" and r.json()["attestation_uid"]
    p = (await client.get(f"{API}/properties/{prop['id']}", headers=users["owner"].headers)).json()
    assert p["registration_status"] == "TOKENIZED" and p["encumbrance"]["status"] == "CLEAR"
    assert (await client.get(f"{API}/liens?mine=true", headers=users["lender"].headers)).json()[0]["status"] == "RELEASED"


async def test_caveat_dismissed_and_upheld(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    body = {"property_id": prop["id"], "reason": "I am a co-heir and did not consent to the sale."}
    r = await client.post(f"{API}/caveats", json=body, headers=users["owner2"].headers)
    assert r.status_code == 201, r.text
    cav = r.json()
    p = (await client.get(f"{API}/properties/{prop['id']}", headers=users["owner"].headers)).json()
    assert p["registration_status"] == "FROZEN" and p["encumbrance"]["status"] == "DISPUTED"

    # buyers cannot even offer on a disputed parcel
    from chain.types import ChainRevert
    try:
        chain.user_offer(users["buyer"].wallet, prop["property_id"], 10)
        raise AssertionError("offer should revert")
    except ChainRevert as exc:
        assert exc.reason in ("PropertyNotTradable", "PropertyEncumbered")

    assert (await client.post(f"{API}/caveats/{cav['id']}/resolve", json={"upheld": False}, headers=users["owner"].headers)).status_code == 403
    r = await client.post(f"{API}/caveats/{cav['id']}/resolve", json={"upheld": False, "notes": "No standing"}, headers=users["officer"].headers)
    assert r.status_code == 200 and r.json()["status"] == "DISMISSED"
    p = (await client.get(f"{API}/properties/{prop['id']}", headers=users["owner"].headers)).json()
    assert p["registration_status"] == "TOKENIZED"

    cav2 = (await client.post(f"{API}/caveats", json=body, headers=users["owner2"].headers)).json()
    r = await client.post(f"{API}/caveats/{cav2['id']}/resolve", json={"upheld": True, "notes": "Forged sale deed"}, headers=users["officer"].headers)
    assert r.status_code == 200 and r.json()["status"] == "UPHELD"
    p = (await client.get(f"{API}/properties/{prop['id']}", headers=users["owner"].headers)).json()
    assert p["registration_status"] == "REVOKED"
    assert (await chain.property_status(prop["property_id"])).name == "REVOKED"
    mine = (await client.get(f"{API}/caveats", headers=users["owner2"].headers)).json()
    assert len(mine) == 2


# ------------------------------------------------------------------ Phase 8: EAS attestations


async def test_attestations_recorded_and_resolvable(client, users, deeds, chain):
    prop = await tokenized_parcel(client, users, deeds)
    uid = prop["attestation_uid"]
    assert uid and uid in chain.attestations
    att = chain.attestations[uid]
    assert att["schema"] == schema_uid("PropertyVerified")
    assert att["recipient"] == users["owner"].wallet
    for d in prop["documents"]:
        assert chain.attestations[d["attestation_uid"]]["schema"] == schema_uid("DocumentForensics")
    pub = (await client.get(f"{API}/public/properties/{prop['id']}")).json()
    assert pub["attestation"]["uid"] == uid


async def test_attestation_failure_does_not_block_approval(client, users, deeds, chain):
    chain.eas_enabled = False
    prop = await tokenized_parcel(client, users, deeds)
    assert prop["registration_status"] == "TOKENIZED" and prop["attestation_uid"] is None
