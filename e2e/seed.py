"""Seeds the E2E backend through its public API + real Hardhat transactions."""
import json, sys, time
import httpx
from web3 import Web3

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import generate_deed as g

API = os.environ.get("E2E_API", "http://127.0.0.1:8000/api/v1")
w3 = Web3(Web3.HTTPProvider(os.environ.get("E2E_RPC", "http://127.0.0.1:8545")))
# Well-known Hardhat development keys for the seeded demo owner (#1) and buyer (#4). Never use on a real network.
KEYS = {"owner": "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d",
        "buyer": "0x47e179ec197488593b187f80a00eb0da91f1b9d0b13f8733639f19c30a34926a"}
c = httpx.Client(timeout=120)

def login(email, pw):
    r = c.post(f"{API}/auth/login", json={"username_or_email": email, "password": pw}); r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}

def ok(r):
    if r.status_code >= 400:
        raise SystemExit(f"{r.request.method} {r.request.url} -> {r.status_code} {r.text}")
    return r.json()

owner = login("owner@tokenestate.io", "ownerpassword123")
buyer = login("buyer@tokenestate.io", "buyerpassword123")
officer = login("officer@tokenestate.io", "officerpassword123")
survey = "118/2B"
x, y, s = 73.7380 + (time.time() % 100) * 0.001, 18.5910, 0.0003
prop = ok(c.post(f"{API}/properties", headers=owner, json={
    "title": "Hinjewadi Garden Plot", "survey_number": survey, "property_type": "Residential", "address": "Phase 1, Hinjewadi",
    "city": "Pune", "district": "Pune", "state": "Maharashtra", "pin_code": "411057", "area": "10000", "land_type": "Non-Agricultural",
    "valuation_in_inr": "8500000", "ulpin": "MH12AB34CD56EF",
    "boundary_geojson": {"type": "Polygon", "coordinates": [[[x, y], [x + s, y], [x + s, y + s], [x, y + s], [x, y]]]}}))
pid = prop["id"]
dates = ("D:20260915101500+05'30'",) * 2
for dt, key, extra in (("DEED", "genuine_scan", {}), ("SEVEN_TWELVE", "genuine_scan", {"docno": "TEST-NSK-0099/2026"})):
    pdf = g.build_digital_pdf({**g.DEEDS[key], **extra}, "TokenEstate Test Generator", "Synthetic Deed Writer", *dates)
    doc = ok(c.post(f"{API}/properties/{pid}/documents", headers=owner, data={"doc_type": dt}, files={"file": (f"{dt.lower()}.pdf", pdf, "application/pdf")}))
    ok(c.post(f"{API}/properties/{pid}/documents/{doc['id']}/approve", headers=officer, json={"notes": "matches records"}))
ok(c.post(f"{API}/properties/{pid}/approve", headers=officer, json={"notes": "Field survey verified"}))
tok = ok(c.post(f"{API}/properties/{pid}/tokenize", headers=owner, json={}))
price = 10**18
ok(c.post(f"{API}/properties/{pid}/listing", headers=owner, json={"price_wei": str(price), "price_inr": "8500000"}))

escrow_addr = ok(c.get(f"{API}/chain/info"))["contracts"]["EscrowManager"]
abi = json.load(open(ROOT / "backend" / "chain" / "abi" / "EscrowManager.json"))
esc = w3.eth.contract(address=escrow_addr, abi=abi)

def send(key, fn, value=0):
    acct = w3.eth.account.from_key(KEYS[key])
    tx = fn.build_transaction({"from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address, "pending"), "value": value, "chainId": 31337})
    h = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
    assert w3.eth.wait_for_transaction_receipt(h).status == 1
    return Web3.to_hex(h)

fee, total = esc.functions.quote(price).call()
offer_tx = send("buyer", esc.functions.offer(Web3.to_bytes(hexstr=prop["blockchain_property_id"]), price), total)
t = ok(c.post(f"{API}/transfers", headers=buyer, json={"property_id": pid, "tx_hash": offer_tx}))
accept_tx = send("owner", esc.functions.accept(t["deal_id"]))
ok(c.post(f"{API}/transfers/{t['id']}/accept", headers=owner, json={"tx_hash": accept_tx}))
out = ({"property_id": pid, "property_code": prop["property_id"], "transfer_id": t["id"], "mint_tx": tok["tx_hash"], "offer_tx": offer_tx})
(Path(__file__).parent / "seed.json").write_text(json.dumps(out))
print(json.dumps(out))
