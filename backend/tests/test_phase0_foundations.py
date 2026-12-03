"""Phase 0: settings safety, RBAC hardening, schema migrations, error mapping."""
import pytest

from core.settings import Settings
from tests.helpers import API, register


async def test_health_reports_chain(client):
    r = await client.get("/")
    assert r.status_code == 200
    body = r.json()
    assert body["chain_mode"] == "mock" and body["chain_reachable"] is True


async def test_self_registration_limited_to_owner_and_buyer(client):
    for role, expected in (("owner", 201), ("buyer", 201), ("officer", 403), ("admin", 403), ("registrar", 403)):
        r = await client.post(f"{API}/auth/register", json={"username": f"u_{role}", "email": f"{role}@x.io", "password": "password123", "role": role})
        assert r.status_code == expected, (role, r.text)


async def test_login_records_audit_and_me(client, users):
    r = await client.post(f"{API}/auth/login", json={"username_or_email": "owner@test.local", "password": "password123"})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    me = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["role"] == "owner"
    events = await client.get(f"{API}/audit/events?source=app&action=LOGIN", headers=users["admin"].headers)
    assert events.json()["items"][0]["action"] == "LOGIN"


async def test_unauthenticated_requests_rejected(client):
    assert (await client.get(f"{API}/properties")).status_code == 401
    r = await client.post(f"{API}/documents/verify-and-hash", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 401


async def test_verify_and_hash_requires_reviewer_role(client, users):
    r = await client.post(f"{API}/documents/verify-and-hash", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}, headers=users["owner"].headers)
    assert r.status_code == 403


async def test_role_management_rules(client, users):
    reg, admin, owner = users["registrar"], users["admin"], users["owner"]
    # registrar cannot mint admins
    r = await client.patch(f"{API}/users/{owner.id}/role", json={"role": "admin"}, headers=reg.headers)
    assert r.status_code == 403
    # registrar can promote owner to lender
    r = await client.patch(f"{API}/users/{owner.id}/role", json={"role": "lender"}, headers=reg.headers)
    assert r.status_code == 200 and r.json()["role"] == "lender"
    # the last admin cannot be demoted
    r = await client.patch(f"{API}/users/{admin.id}/role", json={"role": "owner"}, headers=admin.headers)
    assert r.status_code == 409
    events = (await client.get(f"{API}/audit/events?action=ROLE_CHANGED", headers=admin.headers)).json()["items"]
    assert events and events[0]["details"]["to"] == "lender"


async def test_owner_without_wallet_cannot_register(client):
    from tests.conftest import make_user

    nowallet = await make_user("nowallet", role="owner", wallet=None)
    r = await client.post(f"{API}/properties", json={"title": "x"}, headers=nowallet.headers)
    assert r.status_code == 422  # validation first
    from tests.helpers import parcel

    r = await client.post(f"{API}/properties", json=parcel(), headers=nowallet.headers)
    assert r.status_code == 403


async def test_duplicate_registration_conflicts(client, users):
    await register(client, users["owner"], "11/1")
    r = await client.post(f"{API}/properties", json=__import__("tests.helpers", fromlist=["parcel"]).parcel("11/1"), headers=users["owner"].headers)
    assert r.status_code == 409


def test_production_settings_refuse_unsafe_defaults():
    s = Settings(app_env="production", jwt_secret="", blockchain_service="mock", database_url="postgresql+asyncpg://x/y")
    with pytest.raises(RuntimeError):
        s.validate_for_startup()


async def test_chain_revert_maps_to_409(client, users, chain):
    prop = await register(client, users["owner"], "12/1")
    # tokenizing an unverified parcel reverts in the NFT contract rules (or is refused earlier)
    r = await client.post(f"{API}/properties/{prop['id']}/tokenize", json={}, headers=users["owner"].headers)
    assert r.status_code in (400, 409)
