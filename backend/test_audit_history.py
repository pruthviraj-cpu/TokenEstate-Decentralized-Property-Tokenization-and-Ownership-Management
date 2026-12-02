import uuid
from fastapi.testclient import TestClient

from main import app
from authentication.services.jwt_handler import create_access_token


def test_audit_and_ownership_history_flow():
    with TestClient(app) as client:
        admin_token = create_access_token(
            {"sub": "admin@tokenestate.io", "user_id": 1, "role": "admin"}
        )
        auditor_token = create_access_token(
            {"sub": "auditor@tokenestate.io", "user_id": 6, "role": "auditor"}
        )
        buyer_token = create_access_token(
            {"sub": "buyer@tokenestate.io", "user_id": 5, "role": "buyer"}
        )

        # 1. RBAC: Buyer cannot read global audit log; Auditor & Admin can
        res_buyer = client.get(
            "/api/v1/audit/events",
            headers={"Authorization": f"Bearer {buyer_token}"},
        )
        assert res_buyer.status_code == 403, f"Expected 403 for buyer, got {res_buyer.status_code}"

        res_auditor = client.get(
            "/api/v1/audit/events",
            headers={"Authorization": f"Bearer {auditor_token}"},
        )
        assert res_auditor.status_code == 200, f"Expected 200 for auditor, got {res_auditor.text}"

        # 2. Create ownership timeline (Initial registration -> Sale conveyance)
        test_prop_id = f"PROP-AUDIT-{uuid.uuid4().hex[:8].upper()}"
        owner_1 = "0x7A4F8b2d4A7C159c99Ec1c1106D9412c19e592F1"
        owner_2 = "0x9218d6e3B83F41bCbDe6aF7295D3a37C82C73AF9"
        registrar = "0xAB309F14a601569BdB21E885B9E780c109A0191D"
        tx_init = "0x" + uuid.uuid4().hex + uuid.uuid4().hex
        tx_xfer = "0x" + uuid.uuid4().hex + uuid.uuid4().hex

        r1 = client.post(
            f"/api/v1/audit/properties/{test_prop_id}/ownership-history",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "owner_address": owner_1,
                "owner_name": "Initial Landholder",
                "transfer_type": "INITIAL_REGISTRATION",
                "deed_hash": "0x" + "11" * 32,
                "tx_hash": tx_init,
                "block_number": 15500101,
                "verified_by": registrar,
            },
        )
        assert r1.status_code == 201, r1.text
        rec1 = r1.json()
        assert rec1["sequence_no"] == 1
        assert rec1["previous_owner_address"] is None

        r2 = client.post(
            f"/api/v1/audit/properties/{test_prop_id}/ownership-history",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "owner_address": owner_2,
                "owner_name": "New Buyer",
                "transfer_type": "SALE_CONVEYANCE",
                "deed_hash": "0x" + "22" * 32,
                "tx_hash": tx_xfer,
                "block_number": 15500220,
                "agreed_price_inr": 25000000,
                "agreed_price_matic": 38000,
                "verified_by": registrar,
            },
        )
        assert r2.status_code == 201, r2.text
        rec2 = r2.json()
        assert rec2["sequence_no"] == 2
        assert rec2["previous_owner_address"].lower() == owner_1.lower()

        # 3. Record additional document verification audit event
        r_evt = client.post(
            "/api/v1/audit/events",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "property_id": test_prop_id,
                "event_type": "DocumentVerified",
                "actor_address": registrar,
                "role": "Government Registrar",
                "details": "Sale deed hash matched IPFS CID.",
                "tx_hash": tx_xfer,
                "block_number": 15500220,
            },
        )
        assert r_evt.status_code == 201, r_evt.text

        # 4. Fetch combined timeline
        r_tl = client.get(
            f"/api/v1/audit/properties/{test_prop_id}/timeline",
            headers={"Authorization": f"Bearer {auditor_token}"},
        )
        assert r_tl.status_code == 200, r_tl.text
        tl = r_tl.json()
        assert tl["ownership_count"] == 2
        assert tl["event_count"] >= 3
        assert tl["chain_continuity_valid"] is True
        assert tl["current_owner_address"].lower() == owner_2.lower()

        # 5. Verify cryptographic integrity
        r_ver = client.get(
            f"/api/v1/audit/properties/{test_prop_id}/verify",
            headers={"Authorization": f"Bearer {auditor_token}"},
        )
        assert r_ver.status_code == 200, r_ver.text
        ver = r_ver.json()
        assert ver["verified"] is True
        assert ver["event_hashes_valid"] is True
        assert ver["ownership_chain_valid"] is True
        assert ver["status"] == "VERIFIED"

        # 6. Transaction lookup
        r_tx = client.get(
            f"/api/v1/audit/transactions/{tx_xfer}",
            headers={"Authorization": f"Bearer {auditor_token}"},
        )
        assert r_tx.status_code == 200, r_tx.text
        tx = r_tx.json()
        assert tx["hash"].lower() == tx_xfer.lower()
        assert tx["property_id"] == test_prop_id
        assert len(tx["event_logs"]) >= 1

        print("[PASS] All Audit & Ownership History tests passed!")


if __name__ == "__main__":
    test_audit_and_ownership_history_flow()
