"""Concurrent bill generation and concurrent status changes (requires a seeded DB).

The races are simulated deterministically: the endpoint under test is paused right after it has
read its data (by wrapping a helper it calls at that point), and the competing request runs to
completion through the real endpoint function in a separate database session before the first
one writes. Without the atomic claim / optimistic lock both requests would succeed.
"""
import datetime
import os
import random
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from app.main import app
from app import models, schemas
from app.database import SessionLocal
from app.routers import payments

client = TestClient(app)
COOP = "KMF-MLN-108"
TODAY = datetime.date.today()


def admin_headers():
    r = client.post("/api/auth/admin/login", json={
        "cooperative_code": COOP, "username_or_email": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def new_farmer_with_milk(h):
    uid = f"PAY-{uuid.uuid4().hex[:8].upper()}"
    r = client.post("/api/farmers", headers=h, json={
        "farmer_uid": uid, "full_name": f"Zz Pay Race {uid}", "phone": f"9{uuid.uuid4().int % 10**9:09d}",
        "village": "Race Village", "initial_pin": "5826"})
    assert r.status_code == 201, r.text
    farmer = r.json()
    day = TODAY - datetime.timedelta(days=random.randint(1000, 20000))
    for session, qty in (("morning", 9.5), ("evening", 6.25)):
        m = client.post("/api/milk?allow_duplicate=true", headers=h, json={
            "farmer_id": farmer["id"], "collection_date": day.isoformat(), "session": session,
            "quantity_litres": qty, "fat_percentage": 4.1, "snf_percentage": 8.5})
        assert m.status_code == 201, m.text
    return farmer, day


def as_other_admin(fn, *args, **kwargs):
    """Runs an endpoint function as the seeded admin in its own session (the competing request)."""
    db = SessionLocal()
    try:
        admin = db.query(models.AdminUser).filter(models.AdminUser.username == "admin").first()
        return fn(*args, admin=admin, db=db, **kwargs)
    finally:
        db.close()


def db_rows(farmer_id):
    db = SessionLocal()
    try:
        return [(r.payment_status, r.settlement_id) for r in
                db.query(models.MilkCollection).filter(models.MilkCollection.farmer_id == farmer_id).all()]
    finally:
        db.close()


def settled_notifications(farmer_id):
    db = SessionLocal()
    try:
        return db.query(models.Notification).filter(
            models.Notification.farmer_id == farmer_id, models.Notification.title == "Payment Settled").count()
    finally:
        db.close()


def test_two_generate_bill_requests_for_the_same_milk_bill_it_once(monkeypatch):
    h = admin_headers()
    farmer, day = new_farmer_with_milk(h)
    body = {"farmer_id": farmer["id"], "period_start": day.isoformat(), "period_end": day.isoformat()}
    original = payments._overlapping_bill
    rival = {}

    def read_then_lose_the_race(*args, **kwargs):
        result = original(*args, **kwargs)
        if not rival:  # first call = our request, after it read the pending records
            rival["started"] = True
            rival["bill"] = as_other_admin(payments.create_settlement, schemas.SettlementCreate(**body))
        return result

    monkeypatch.setattr(payments, "_overlapping_bill", read_then_lose_the_race)
    r = client.post("/api/payments/settle", headers=h, json=body)
    monkeypatch.undo()

    assert r.status_code == 409, r.text
    assert "just billed by someone else" in r.json()["detail"]
    winner = rival["bill"].id
    bills = client.get(f"/api/payments?farmer_id={farmer['id']}", headers=h).json()
    assert [b["id"] for b in bills] == [winner]          # the loser left no (empty) bill behind
    assert db_rows(farmer["id"]) == [("approved", winner)] * 2
    assert bills[0]["approved_amount"] == rival["bill"].approved_amount > 0


def test_pay_and_cancel_at_the_same_time_cancel_wins(monkeypatch):
    h = admin_headers()
    farmer, day = new_farmer_with_milk(h)
    bill = client.post("/api/payments/settle", headers=h, json={
        "farmer_id": farmer["id"], "period_start": day.isoformat(), "period_end": day.isoformat()}).json()
    original = payments._find
    rival = {}

    def read_then_lose_the_race(*args, **kwargs):
        settlement = original(*args, **kwargs)
        if not rival:
            rival["started"] = True
            as_other_admin(payments.update_settlement_status, bill["id"],
                           schemas.SettlementUpdate(status="cancelled", note="Wrong period, will re-bill"))
        return settlement

    monkeypatch.setattr(payments, "_find", read_then_lose_the_race)
    r = client.put(f"/api/payments/{bill['id']}", headers=h, json={"status": "completed", "reference_no": "UTR-RACE-1"})
    monkeypatch.undo()

    assert r.status_code == 409, r.text
    assert "changed by someone else" in r.json()["detail"]
    now = client.get(f"/api/payments/{bill['id']}", headers=h).json()
    assert now["status"] == "cancelled" and now["paid_amount"] == 0 and now["payment_date"] is None
    assert [x["to_status"] for x in now["history"]] == ["approved", "cancelled"]
    assert db_rows(farmer["id"]) == [("pending", None)] * 2   # released, not settled
    assert settled_notifications(farmer["id"]) == 0


def test_cancel_and_pay_at_the_same_time_pay_wins(monkeypatch):
    h = admin_headers()
    farmer, day = new_farmer_with_milk(h)
    bill = client.post("/api/payments/settle", headers=h, json={
        "farmer_id": farmer["id"], "period_start": day.isoformat(), "period_end": day.isoformat()}).json()
    original = payments._find
    rival = {}

    def read_then_lose_the_race(*args, **kwargs):
        settlement = original(*args, **kwargs)
        if not rival:
            rival["started"] = True
            as_other_admin(payments.update_settlement_status, bill["id"],
                           schemas.SettlementUpdate(status="completed", reference_no="UTR-RACE-2"))
        return settlement

    monkeypatch.setattr(payments, "_find", read_then_lose_the_race)
    r = client.put(f"/api/payments/{bill['id']}", headers=h, json={"status": "cancelled", "note": "Duplicate bill, cancelling"})
    monkeypatch.undo()

    assert r.status_code == 409, r.text
    now = client.get(f"/api/payments/{bill['id']}", headers=h).json()
    assert now["status"] == "completed" and now["paid_amount"] == bill["approved_amount"]
    assert [x["to_status"] for x in now["history"]] == ["approved", "completed"]
    assert db_rows(farmer["id"]) == [("settled", bill["id"])] * 2
    assert settled_notifications(farmer["id"]) == 1


def test_hold_and_resume_race_keeps_a_single_history_entry(monkeypatch):
    h = admin_headers()
    farmer, day = new_farmer_with_milk(h)
    bill = client.post("/api/payments/settle", headers=h, json={
        "farmer_id": farmer["id"], "period_start": day.isoformat(), "period_end": day.isoformat()}).json()
    original = payments._find
    rival = {}

    def read_then_lose_the_race(*args, **kwargs):
        settlement = original(*args, **kwargs)
        if not rival:
            rival["started"] = True
            as_other_admin(payments.update_settlement_status, bill["id"],
                           schemas.SettlementUpdate(status="on_hold", note="IFSC being verified"))
        return settlement

    monkeypatch.setattr(payments, "_find", read_then_lose_the_race)
    r = client.put(f"/api/payments/{bill['id']}", headers=h, json={"status": "failed", "note": "NEFT returned by bank"})
    monkeypatch.undo()

    assert r.status_code == 409
    now = client.get(f"/api/payments/{bill['id']}", headers=h).json()
    assert now["status"] == "on_hold" and now["status_note"] == "IFSC being verified"
    assert [x["to_status"] for x in now["history"]] == ["approved", "on_hold"]
    # Once refreshed, the admin can act on the current state normally.
    ok = client.put(f"/api/payments/{bill['id']}", headers=h, json={"status": "approved", "note": "IFSC verified"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
