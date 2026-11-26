"""Settlement status workflow: pending payment -> on hold / failed / paid / cancelled."""
import datetime
import itertools
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
COOP = "KMF-MLN-108"
# A random block of far-past days per run: unique within a run and (practically) across re-runs
_day_offsets = itertools.count(random.randint(3000, 30000))


def admin_headers():
    r = client.post("/api/auth/admin/login", json={"cooperative_code": COOP, "username_or_email": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def farmer_headers(uid="DS-FARM-104"):
    r = client.post("/api/auth/farmer/login", json={"cooperative_code": COOP, "farmer_uid_or_phone": uid, "pin": "1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def new_bill(h, uid="DS-FARM-104", litres=(10.0, 6.5)):
    """Records milk on a fresh past day and bills it. Returns (settlement, farmer_id, day)."""
    farmer = next(f for f in client.get("/api/farmers", headers=h).json() if f["farmer_uid"] == uid)
    day = (datetime.date.today() - datetime.timedelta(days=next(_day_offsets))).isoformat()
    for session, qty in zip(("morning", "evening"), litres):
        r = client.post("/api/milk?allow_duplicate=true", headers=h, json={
            "farmer_id": farmer["id"], "collection_date": day, "session": session,
            "quantity_litres": qty, "fat_percentage": 4.2, "snf_percentage": 8.6})
        assert r.status_code == 201, r.text
    st = client.post("/api/payments/settle", headers=h, json={"farmer_id": farmer["id"], "period_start": day, "period_end": day})
    assert st.status_code == 201, st.text
    return st.json(), farmer["id"], day


def put(h, sid, **body):
    return client.put(f"/api/payments/{sid}", headers=h, json=body)


def records(h, farmer_id, day):
    return client.get(f"/api/milk?farmer_id={farmer_id}&start_date={day}&end_date={day}", headers=h).json()


def test_new_bill_is_pending_payment_with_history_and_allowed_actions():
    h = admin_headers()
    s, farmer_id, day = new_bill(h)
    assert s["status"] == "approved"
    assert set(s["allowed_transitions"]) == {"completed", "on_hold", "failed", "cancelled"}
    assert len(s["history"]) == 1 and s["history"][0]["to_status"] == "approved"
    assert s["farmer_bank_last4"] is None or len(s["farmer_bank_last4"]) <= 4
    assert all(r["payment_status"] == "approved" for r in records(h, farmer_id, day))


def test_hold_then_resume_then_pay_with_reference():
    h = admin_headers()
    s, farmer_id, day = new_bill(h)
    sid = s["id"]
    assert put(h, sid, status="on_hold").status_code == 422  # reason required
    held = put(h, sid, status="on_hold", note="Bank IFSC mismatch, awaiting correct details")
    assert held.status_code == 200 and held.json()["status"] == "on_hold"
    assert set(held.json()["allowed_transitions"]) == {"approved", "completed", "cancelled"}
    assert held.json()["status_note"].startswith("Bank IFSC")
    assert all(r["payment_status"] == "approved" for r in records(h, farmer_id, day))

    assert put(h, sid, status="approved", note="IFSC corrected").json()["status"] == "approved"

    # Paying needs a real bank reference unless it is cash.
    assert put(h, sid, status="completed").status_code == 422
    assert put(h, sid, status="completed", reference_no="UTR1", payment_date=(datetime.date.today() + datetime.timedelta(days=1)).isoformat()).status_code == 422
    assert put(h, sid, status="completed", reference_no="UTR998877", paid_amount=s["approved_amount"] + 1).status_code == 422
    paid = put(h, sid, status="completed", reference_no="UTR998877", payment_mode="NEFT / RTGS")
    assert paid.status_code == 200, paid.text
    body = paid.json()
    assert body["status"] == "completed" and body["paid_amount"] == s["approved_amount"]
    assert body["reference_no"] == "UTR998877" and body["allowed_transitions"] == []
    assert [x["to_status"] for x in body["history"]] == ["approved", "on_hold", "approved", "completed"]
    assert all(x["admin_name"] for x in body["history"])
    assert all(r["payment_status"] == "settled" for r in records(h, farmer_id, day))

    # Final: nothing can change a paid settlement.
    for target in ("approved", "on_hold", "failed", "cancelled"):
        assert put(h, sid, status=target, note="trying to change a paid bill").status_code == 409


def test_failed_then_retry_and_cash_payment_without_reference():
    h = admin_headers()
    s, _, _ = new_bill(h)
    sid = s["id"]
    assert put(h, sid, status="failed", note="NEFT returned: account closed").json()["status"] == "failed"
    assert put(h, sid, status="approved").json()["status"] == "approved"  # retry; note optional
    cash = put(h, sid, status="completed", payment_mode="Cash Settlement")
    assert cash.status_code == 200 and cash.json()["status"] == "completed"


def test_short_payment_needs_a_note():
    h = admin_headers()
    s, _, _ = new_bill(h)
    short = s["approved_amount"] - 10
    assert put(h, s["id"], status="completed", reference_no="UTR5551", paid_amount=short).status_code == 422
    ok = put(h, s["id"], status="completed", reference_no="UTR5551", paid_amount=short, note="Rs 10 feed advance deducted")
    assert ok.status_code == 200 and abs(ok.json()["paid_amount"] - short) < 0.005


def test_cancel_releases_records_for_rebilling():
    h = admin_headers()
    s, farmer_id, day = new_bill(h)
    assert put(h, s["id"], status="cancelled", note="x").status_code == 422  # reason too short
    c = put(h, s["id"], status="cancelled", note="Wrong period selected, will re-bill")
    assert c.status_code == 200 and c.json()["status"] == "cancelled" and c.json()["allowed_transitions"] == []
    assert all(r["payment_status"] == "pending" for r in records(h, farmer_id, day))
    # The released records can be billed again.
    again = client.post("/api/payments/settle", headers=h, json={"farmer_id": farmer_id, "period_start": day, "period_end": day})
    assert again.status_code == 201 and again.json()["approved_amount"] == s["approved_amount"]
    assert put(h, s["id"], status="approved").status_code == 409  # cancelled is final


def test_invalid_requests_are_rejected():
    h = admin_headers()
    s, _, _ = new_bill(h)
    assert put(h, s["id"], status="paid").status_code == 422          # not a workflow status
    assert put(h, s["id"], status="approved").status_code == 409      # already pending payment
    assert put(h, 9999999, status="on_hold", note="does not exist").status_code == 404


def test_farmer_sees_status_reason_and_notifications_but_cannot_change_anything():
    h = admin_headers()
    s, _, _ = new_bill(h, uid="DS-FARM-104")
    put(h, s["id"], status="on_hold", note="Aadhaar seeding pending at bank")
    me = farmer_headers("DS-FARM-104")
    mine = client.get("/api/payments", headers=me).json()
    held = next(x for x in mine if x["id"] == s["id"])
    assert held["status"] == "on_hold" and held["status_note"] == "Aadhaar seeding pending at bank"
    assert client.get(f"/api/payments/{s['id']}", headers=me).status_code == 200
    titles = [n["title"] for n in client.get("/api/notifications", headers=me).json()]
    assert "Payment On Hold" in titles
    # Farmers cannot change settlements, and cannot read other farmers' settlements.
    assert put(me, s["id"], status="approved").status_code == 403
    other = farmer_headers("DS-FARM-105")
    assert client.get(f"/api/payments/{s['id']}", headers=other).status_code == 404
    assert all(x["farmer_id"] != s["farmer_id"] for x in client.get("/api/payments", headers=other).json())
