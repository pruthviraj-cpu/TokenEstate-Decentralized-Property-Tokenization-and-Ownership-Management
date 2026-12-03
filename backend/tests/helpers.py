API = "/api/v1"

# ~30 m x 30 m square near Pune (lon, lat)
BASE_LON, BASE_LAT = 73.7380, 18.5910
STEP = 0.0003


def square(dx: float = 0.0, dy: float = 0.0, size: float = STEP) -> dict:
    x, y = BASE_LON + dx, BASE_LAT + dy
    return {"type": "Polygon", "coordinates": [[[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]]}


def parcel(survey: str = "402/A", **extra) -> dict:
    body = {
        "title": f"Plot {survey}", "survey_number": survey, "property_type": "Residential", "address": "Hinjewadi Phase 1",
        "city": "Pune", "district": "Pune", "state": "Maharashtra", "pin_code": "411057", "area": "1200",
        "land_type": "Non-Agricultural", "valuation_in_inr": "8500000",
    }
    body.update(extra)
    return body


async def register(client, actor, survey: str = "402/A", **extra) -> dict:
    r = await client.post(f"{API}/properties", json=parcel(survey, **extra), headers=actor.headers)
    assert r.status_code == 201, r.text
    return r.json()


async def upload(client, actor, pid: str, doc_type: str, data: bytes, name: str = "doc.pdf"):
    return await client.post(f"{API}/properties/{pid}/documents", data={"doc_type": doc_type},
                             files={"file": (name, data, "application/pdf")}, headers=actor.headers)


async def verified_parcel(client, users, deeds, survey: str = "402/A", **extra) -> dict:
    """Registered -> required documents uploaded & approved -> officer-approved."""
    prop = await register(client, users["owner"], survey, **extra)
    pid = prop["id"]
    for doc_type, key in (("DEED", "deed"), ("SEVEN_TWELVE", "seven_twelve")):
        r = await upload(client, users["owner"], pid, doc_type, deeds[key], f"{key}.pdf")
        assert r.status_code == 201, r.text
        doc = r.json()
        r = await client.post(f"{API}/properties/{pid}/documents/{doc['id']}/approve", json={"notes": "ok"}, headers=users["officer"].headers)
        assert r.status_code == 200, r.text
    r = await client.post(f"{API}/properties/{pid}/approve", json={"notes": "Field survey matches"}, headers=users["officer"].headers)
    assert r.status_code == 200, r.text
    return r.json()


async def tokenized_parcel(client, users, deeds, survey: str = "402/A", **extra) -> dict:
    prop = await verified_parcel(client, users, deeds, survey, **extra)
    r = await client.post(f"{API}/properties/{prop['id']}/tokenize", json={}, headers=users["owner"].headers)
    assert r.status_code == 200, r.text
    r = await client.get(f"{API}/properties/{prop['id']}", headers=users["owner"].headers)
    return r.json()
