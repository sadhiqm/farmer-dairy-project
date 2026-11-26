"""Milk entry and rate-rule edge cases: corrections keep fat/SNF, billed slots refuse early, races
return 409 not 500, wrong entries can be removed (voided), rule validation and non-overlapping dates."""
import datetime
import itertools
import os
import random
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.routers import milk as milk_router
from app.security import hash_password

client = TestClient(app)
COOP = "KMF-MLN-108"
_days = itertools.count(random.randint(3000, 30000))


def admin(coop=COOP, user="admin", password="admin123"):
    r = client.post("/api/auth/admin/login", json={"cooperative_code": coop, "username_or_email": user, "password": password})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def farmer_id(h, uid="DS-FARM-103"):
    return next(f["id"] for f in client.get("/api/farmers", headers=h).json() if f["farmer_uid"] == uid)


def day():
    return (datetime.date.today() - datetime.timedelta(days=next(_days))).isoformat()


def record(h, fid, when, session="morning", **extra):
    body = {"farmer_id": fid, "collection_date": when, "session": session, "quantity_litres": 10,
            "fat_percentage": 5.0, "snf_percentage": 9.0, **extra}
    return client.post("/api/milk", headers=h, json=body)


# ------------------------------ milk ------------------------------

def test_correction_keeps_fat_and_snf_so_the_price_does_not_drift():
    h = admin()
    r = record(h, farmer_id(h), day())
    assert r.status_code == 201, r.text
    rec = r.json()
    once = client.put(f"/api/milk/{rec['id']}", headers=h, json={"quantity_litres": 12, "reason": "Re-measured can"}).json()
    assert once["fat_percentage"] == 5.0 and once["snf_percentage"] == 9.0
    assert once["rate_per_litre"] == rec["rate_per_litre"]
    twice = client.put(f"/api/milk/{rec['id']}", headers=h, json={"quantity_litres": 12, "reason": "Checked again"}).json()
    assert twice["rate_per_litre"] == rec["rate_per_litre"] and twice["total_amount"] == once["total_amount"]
    assert twice["audits"][-1]["new_fat"] == 5.0


def test_billed_slot_is_refused_straight_away_without_offering_an_overwrite():
    h = admin()
    fid, when = farmer_id(h), day()
    assert record(h, fid, when).status_code == 201
    assert client.post("/api/payments/settle", headers=h, json={"farmer_id": fid, "period_start": when, "period_end": when}).status_code == 201
    r = record(h, fid, when, quantity_litres=3)
    assert r.status_code == 409 and "already billed" in r.json()["detail"] and not r.json()["detail"].startswith("Duplicate")
    r = client.post("/api/milk?overwrite=true", headers=h, json={"farmer_id": fid, "collection_date": when, "session": "morning", "quantity_litres": 3})
    assert r.status_code == 409


def test_simultaneous_entry_for_the_same_session_returns_409_not_500(monkeypatch):
    h = admin()
    fid, when = farmer_id(h), day()
    real_resolve = milk_router.resolve_rate_rule

    def other_clerk_saves_first(db, coop_id, target_date):
        # Runs after the duplicate check and before the insert: another request wins the race.
        other = SessionLocal()
        try:
            rule = real_resolve(other, coop_id, target_date)
            other.add(models.MilkCollection(cooperative_id=coop_id, farmer_id=fid, collection_date=target_date,
                                            session="morning", quantity_litres=7, rate_per_litre=40, total_amount=280,
                                            rate_rule_id=rule.id, payment_status="pending", record_status="recorded"))
            other.commit()
        finally:
            other.close()
        return real_resolve(db, coop_id, target_date)

    monkeypatch.setattr(milk_router, "resolve_rate_rule", other_clerk_saves_first)
    r = record(h, fid, when)
    assert r.status_code == 409 and r.json()["detail"].startswith("Duplicate entry"), r.text


def test_quantity_and_quality_limits():
    h = admin()
    fid = farmer_id(h)
    assert record(h, fid, day(), quantity_litres=0.05).status_code == 422
    assert record(h, fid, day(), quantity_litres=12.35).status_code == 201       # two decimals are fine
    assert record(h, fid, day(), fat_percentage=0.5).status_code == 422
    assert record(h, fid, day(), snf_percentage=3.0).status_code == 422
    r = client.post("/api/milk", headers={**h, "Content-Type": "application/json"},
                    content=f'{{"farmer_id": {fid}, "collection_date": "{day()}", "session": "morning", "quantity_litres": NaN}}')
    assert r.status_code == 422
    long_reason = client.put(f"/api/milk/{record(h, fid, day()).json()['id']}", headers=h,
                             json={"quantity_litres": 9, "reason": "x" * 256})
    assert long_reason.status_code == 422


def test_wrong_entry_can_be_removed_and_the_slot_reused():
    h = admin()
    fid, when = farmer_id(h), day()
    rec = record(h, fid, when).json()
    assert client.post(f"/api/milk/{rec['id']}/void", headers=h, json={"reason": "x"}).status_code == 422
    r = client.post(f"/api/milk/{rec['id']}/void", headers=h, json={"reason": "Entered under the wrong farmer"})
    assert r.status_code == 200 and "Removed" in r.json()["message"]
    assert client.post(f"/api/milk/{rec['id']}/void", headers=h, json={"reason": "again please"}).status_code == 409
    assert client.put(f"/api/milk/{rec['id']}", headers=h, json={"quantity_litres": 5, "reason": "fix it"}).status_code == 409

    listed = client.get(f"/api/milk?farmer_id={fid}&start_date={when}&end_date={when}", headers=h).json()
    assert listed == []
    voided = client.get(f"/api/milk?farmer_id={fid}&start_date={when}&end_date={when}&record_status=void", headers=h).json()
    assert len(voided) == 1 and voided[0]["quantity_litres"] == 0 and voided[0]["audits"][-1]["reason"].startswith("Removed:")
    summary = client.get(f"/api/milk/summary?farmer_id={fid}&start_date={when}&end_date={when}", headers=h).json()
    assert summary["total_records"] == 0 and summary["total_amount"] == 0

    again = record(h, fid, when, quantity_litres=6)  # the freed slot takes a new entry without a duplicate prompt
    assert again.status_code == 201 and again.json()["id"] == rec["id"] and again.json()["quantity_litres"] == 6
    assert again.json()["payment_status"] == "pending"


def test_billed_entries_cannot_be_removed_and_other_cooperatives_cannot_see_them():
    h = admin()
    fid, when = farmer_id(h), day()
    rec = record(h, fid, when).json()
    client.post("/api/payments/settle", headers=h, json={"farmer_id": fid, "period_start": when, "period_end": when})
    r = client.post(f"/api/milk/{rec['id']}/void", headers=h, json={"reason": "too late now"})
    assert r.status_code == 409 and "billed" in r.json()["detail"]
    code, other = _fresh_cooperative()
    assert client.post(f"/api/milk/{rec['id']}/void", headers=other, json={"reason": "not mine"}).status_code == 404


def test_summary_accepts_the_same_filters_as_the_list():
    h = admin()
    fid, when = farmer_id(h, "DS-FARM-104"), day()
    record(h, fid, when, session="morning")
    record(h, fid, when, session="evening", quantity_litres=4)
    q = f"start_date={when}&end_date={when}&search=DS-FARM-104&payment_status=pending"
    rows = client.get(f"/api/milk?{q}", headers=h).json()
    summary = client.get(f"/api/milk/summary?{q}", headers=h).json()
    assert summary["total_records"] == len(rows) == 2
    assert abs(summary["total_litres"] - sum(r["quantity_litres"] for r in rows)) < 0.05


# ------------------------------ rates ------------------------------

def _fresh_cooperative():
    code = f"RT-{uuid.uuid4().hex[:6].upper()}"
    db = SessionLocal()
    try:
        coop = models.Cooperative(name="Rate Test Dairy", code=code, locality="Test", contact_phone="0")
        db.add(coop)
        db.flush()
        name = f"rate{uuid.uuid4().hex[:6]}"
        db.add(models.AdminUser(cooperative_id=coop.id, username=name, email=f"{name}@example.com", full_name="Rate Admin",
                                role="admin", password_hash=hash_password("ratepass99"), is_active=True))
        db.commit()
    finally:
        db.close()
    return code, admin(code, name, "ratepass99")


def _rule(**over):
    base = {"rule_name": "Test", "calculation_method": "fat_snf_formula", "base_rate": 40, "flat_rate": 40,
            "base_fat": 4.0, "base_snf": 8.5, "fat_rate_step": 0.45, "snf_rate_step": 0.3,
            "min_fat": 2, "max_fat": 12, "min_snf": 5, "max_snf": 12, "min_rate": 20, "max_rate": 80}
    return {**base, **over}


def test_rate_rule_values_are_validated():
    _, h = _fresh_cooperative()
    for bad in ({"flat_rate": -5, "calculation_method": "flat_rate"}, {"base_rate": -10, "min_rate": 0},
                {"min_rate": 90}, {"min_fat": 12, "max_fat": 2}, {"fat_rate_step": -1},
                {"calculation_method": "magic"}, {"base_rate": 85}):
        r = client.post("/api/rates", headers=h, json=_rule(**bad))
        assert r.status_code == 422, (bad, r.text)
    r = client.post("/api/rates", headers=h, json=_rule(calculation_method="FLAT_RATE", flat_rate=60))
    assert r.status_code == 201 and r.json()["calculation_method"] == "flat_rate"
    calc = client.get("/api/rates/calculate?quantity=10&fat=4&snf=8.5", headers=h).json()
    assert calc["rate_per_litre"] == 60 and calc["total_amount"] == 600
    for q in ("quantity=nan", "quantity=inf", "quantity=10&fat=nan", "quantity=-1", "quantity=10&snf=40"):
        assert client.get(f"/api/rates/calculate?{q}", headers=h).status_code == 422, q


def test_rule_dates_never_overlap_and_backdated_rules_fill_only_the_gap():
    _, h = _fresh_cooperative()
    today = datetime.date.today()
    r2 = client.post("/api/rates", headers=h, json=_rule(base_rate=45, effective_date=str(today - datetime.timedelta(days=10)))).json()
    r3 = client.post("/api/rates", headers=h, json=_rule(base_rate=50, effective_date=str(today - datetime.timedelta(days=30))))
    assert r3.status_code == 201
    assert r3.json()["effective_to"] == str(today - datetime.timedelta(days=11)) and r3.json()["is_active"] is False
    assert client.get("/api/rates/current", headers=h).json()["id"] == r2["id"]
    assert client.get(f"/api/rates/current?date={today - datetime.timedelta(days=20)}", headers=h).json()["id"] == r3.json()["id"]

    # Same start date as R2 -> R2 is replaced.
    r4 = client.post("/api/rates", headers=h, json=_rule(base_rate=47, effective_date=str(today - datetime.timedelta(days=10)))).json()
    current = client.get("/api/rates/current", headers=h).json()
    assert current["id"] == r4["id"] and current["base_rate"] == 47
    rules = client.get("/api/rates", headers=h).json()
    assert sum(1 for x in rules if x["is_active"]) == 1
