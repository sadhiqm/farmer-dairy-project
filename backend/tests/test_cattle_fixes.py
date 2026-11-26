"""Cattle & reminder edge cases: ownership of reminder animals, input validation, robust herd list,
farmer vs vet record rights, computed status filter, global tag uniqueness, clearing optional fields."""
import datetime
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from sqlalchemy import text

from app import models
from app.database import SessionLocal
from app.main import app
from app.security import hash_password
from app.timeutil import local_today

client = TestClient(app)
COOP = "KMF-MLN-108"
OTHER_COOP = "KMF-CATTLE-T2"
OTHER_ADMIN = ("cattlet2admin", "CattleT2pass9")


def admin_login(user="admin", password="admin123", coop=COOP):
    r = client.post("/api/auth/admin/login", json={"cooperative_code": coop, "username_or_email": user, "password": password})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def farmer_login(uid, pin="5826", coop=COOP):
    r = client.post("/api/auth/farmer/login", json={"cooperative_code": coop, "farmer_uid_or_phone": uid, "pin": pin})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def other_coop_admin():
    db = SessionLocal()
    try:
        if not db.query(models.Cooperative).filter_by(code=OTHER_COOP).first():
            coop = models.Cooperative(name="Cattle Test Dairy 2", code=OTHER_COOP, locality="Test", contact_phone="0000000000")
            db.add(coop)
            db.flush()
            db.add(models.AdminUser(cooperative_id=coop.id, username=OTHER_ADMIN[0], email="cattlet2@example.com",
                                    full_name="Cattle T2 Admin", password_hash=hash_password(OTHER_ADMIN[1]), is_active=True))
            db.commit()
    finally:
        db.close()
    return admin_login(*OTHER_ADMIN, coop=OTHER_COOP)


def new_farmer(h, village=None):
    body = {"farmer_uid": f"CT-{uuid.uuid4().hex[:8].upper()}", "full_name": "Cattle Test Farmer",
            "phone": f"9{uuid.uuid4().int % 10**9:09d}", "village": village or f"CattleVillage-{uuid.uuid4().hex[:6]}",
            "initial_pin": "5826"}
    r = client.post("/api/farmers", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def new_cow(h, farmer_id, **extra):
    body = {"farmer_id": farmer_id, "tag_number": f"CT-{uuid.uuid4().hex[:10]}", "name": "Gowri", "breed": "Gir",
            "age_years": 4, "daily_yield_estimate": 9, **extra}
    r = client.post("/api/cattle", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def new_reminder(h, farmer_id, cattle_id=None, days=10, title=None):
    r = client.post("/api/cattle/reminders", headers=h, json={
        "farmer_id": farmer_id, "cattle_id": cattle_id, "title": title or f"FMD {uuid.uuid4().hex[:6]}",
        "care_type": "vaccination", "due_date": (local_today() + datetime.timedelta(days=days)).isoformat()})
    assert r.status_code == 201, r.text
    return r.json()


# ----------------------------------------------------------------- bug 1: reminder ownership

def test_reminder_cannot_target_another_farmers_or_cooperatives_cow():
    h = admin_login()
    owner, other = new_farmer(h), new_farmer(h)
    cow = new_cow(h, owner["id"])
    due = (local_today() + datetime.timedelta(days=9)).isoformat()

    r = client.post("/api/cattle/reminders", headers=h, json={
        "farmer_id": other["id"], "cattle_id": cow["id"], "title": "FMD", "care_type": "vaccination", "due_date": due})
    assert r.status_code == 422 and cow["tag_number"].upper() in r.json()["detail"]

    h2 = other_coop_admin()
    foreign_cow = new_cow(h2, new_farmer(h2)["id"])
    r = client.post("/api/cattle/reminders", headers=h, json={
        "farmer_id": owner["id"], "cattle_id": foreign_cow["id"], "title": "FMD", "care_type": "vaccination", "due_date": due})
    assert r.status_code == 404

    ok = new_reminder(h, owner["id"], cow["id"])
    assert ok["cattle_tag"] == cow["tag_number"] and ok["cattle_id"] == cow["id"]
    herd = new_reminder(h, owner["id"])  # herd-level reminder: no animal
    assert herd["cattle_id"] is None


def test_old_mismatched_reminders_are_not_shown_on_someone_elses_cow():
    h = admin_login()
    owner, other = new_farmer(h), new_farmer(h)
    cow = new_cow(h, owner["id"])
    db = SessionLocal()
    try:  # a row written by the old code: reminder of `other` pointing at `owner`'s cow
        bad = models.CattleReminder(cooperative_id=cow["cooperative_id"], farmer_id=other["id"], cattle_id=cow["id"],
                                    title="Legacy cross-link", care_type="vaccination",
                                    due_date=local_today() + datetime.timedelta(days=5), status="upcoming")
        db.add(bad)
        db.commit()
        bad_id = bad.id
    finally:
        db.close()
    shown = client.get(f"/api/cattle/{cow['id']}", headers=h).json()
    assert bad_id not in [r["id"] for r in shown["reminders"]]
    theirs = client.get("/api/cattle/reminders", headers=farmer_login(other["farmer_uid"])).json()
    leaked = next(r for r in theirs if r["id"] == bad_id)
    assert leaked["cattle_name"] is None and leaked["cattle_tag"] is None and leaked["cattle_id"] is None


# ----------------------------------------------------------------- bug 4: validation + robust list

def send_json(method, url, headers, body):
    """Python's json writes NaN / Infinity literals, which some clients send; httpx's json= refuses to."""
    return client.request(method, url, content=json.dumps(body), headers={**headers, "Content-Type": "application/json"})


def test_cattle_numbers_and_text_are_validated():
    h = admin_login()
    fid = new_farmer(h)["id"]
    base = {"farmer_id": fid, "tag_number": f"V-{uuid.uuid4().hex[:8]}", "name": "Kaveri", "breed": "Gir"}
    for bad in ({"daily_yield_estimate": float("nan")}, {"daily_yield_estimate": float("inf")},
                {"daily_yield_estimate": -1}, {"age_years": -2}, {"age_years": float("nan")},
                {"tag_number": "   "}, {"name": ""}, {"breed": "  "}):
        r = send_json("POST", "/api/cattle", h, {**base, **bad})
        assert r.status_code == 422, (bad, r.text)
    cow = new_cow(h, fid)
    for bad in ({"daily_yield_estimate": float("nan")}, {"age_years": -1}, {"name": "  "}, {"name": None},
                {"breed": None}, {"daily_yield_estimate": None}):
        r = send_json("PUT", f"/api/cattle/{cow['id']}", h, bad)
        assert r.status_code == 422, (bad, r.text)
    assert client.get("/api/cattle", headers=h).status_code == 200


def test_herd_list_survives_bad_numbers_already_in_the_database():
    h = admin_login()
    fid = new_farmer(h)["id"]
    cows = [new_cow(h, fid), new_cow(h, fid)]
    db = SessionLocal()
    try:
        db.execute(text("UPDATE cattle SET daily_yield_estimate = :y, age_years = :a WHERE id = :i"),
                   {"y": float("inf"), "a": float("-inf"), "i": cows[0]["id"]})
        db.execute(text("UPDATE cattle SET daily_yield_estimate = NULL, gender = NULL WHERE id = :i"), {"i": cows[1]["id"]})
        db.commit()
        r = client.get("/api/cattle", headers=h)
        assert r.status_code == 200, r.text
        by_id = {c["id"]: c for c in r.json()}
        assert by_id[cows[0]["id"]]["daily_yield_estimate"] == 0.0 and by_id[cows[0]["id"]]["age_years"] is None
        assert by_id[cows[1]["id"]]["daily_yield_estimate"] == 0.0 and by_id[cows[1]["id"]]["gender"] == "Female"
        assert client.get(f"/api/cattle/{cows[0]['id']}", headers=h).status_code == 200
    finally:
        for c in cows:  # leave no odd rows behind for other test modules
            db.execute(text("DELETE FROM cattle WHERE id = :i"), {"i": c["id"]})
        db.commit()
        db.close()


# ----------------------------------------------------------------- bug 5: who may change the vet record

def test_farmer_can_only_mark_own_reminder_done_with_a_note():
    h = admin_login()
    f = new_farmer(h)
    me = farmer_login(f["farmer_uid"])
    rem = new_reminder(h, f["id"])
    client.put(f"/api/cattle/reminders/{rem['id']}", headers=h, json={"status": "upcoming", "veterinarian_notes": "Dose 2ml s/c"})

    for body in ({"status": "completed", "administered_by": "Me"}, {"status": "completed", "next_due_date": "2030-01-01"},
                 {"status": "cancelled"}, {"status": "upcoming"}, {"status": "completed", "guidance": "skip"}):
        r = client.put(f"/api/cattle/reminders/{rem['id']}", headers=me, json=body)
        assert r.status_code == 403, (body, r.text)
    assert client.put(f"/api/cattle/reminders/{rem['id']}", headers=me, json={"status": "bogus"}).status_code == 422

    tomorrow = (local_today() + datetime.timedelta(days=1)).isoformat()
    r = client.put(f"/api/cattle/reminders/{rem['id']}", headers=me, json={"status": "completed", "administered_date": tomorrow})
    assert r.status_code == 422

    r = client.put(f"/api/cattle/reminders/{rem['id']}", headers=me, json={"status": "completed", "note": "Done at camp"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "completed" and body["administered_date"] == local_today().isoformat()
    assert body["veterinarian_notes"].startswith("Dose 2ml s/c") and "Farmer note" in body["veterinarian_notes"]
    assert body["administered_by"] is None

    other = new_farmer(h)
    r = client.put(f"/api/cattle/reminders/{rem['id']}", headers=farmer_login(other["farmer_uid"]), json={"status": "completed"})
    assert r.status_code == 403

    cancelled = new_reminder(h, f["id"])
    client.put(f"/api/cattle/reminders/{cancelled['id']}", headers=h, json={"status": "cancelled"})
    assert client.put(f"/api/cattle/reminders/{cancelled['id']}", headers=me, json={"status": "completed"}).status_code == 409


def test_admin_reopening_a_completed_reminder_really_reopens_it():
    h = admin_login()
    f = new_farmer(h)
    rem = new_reminder(h, f["id"], days=20)
    done = client.put(f"/api/cattle/reminders/{rem['id']}", headers=h, json={"status": "completed", "administered_by": "Dr. Vet"})
    assert done.json()["status"] == "completed" and done.json()["administered_date"]
    reopened = client.put(f"/api/cattle/reminders/{rem['id']}", headers=h, json={"status": "upcoming"})
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "upcoming" and reopened.json()["administered_date"] is None
    listed = [r for r in client.get(f"/api/cattle/reminders?farmer_id={f['id']}", headers=h).json() if r["id"] == rem["id"]]
    assert listed[0]["status"] == "upcoming"
    r = client.put(f"/api/cattle/reminders/{rem['id']}", headers=h, json={"status": "upcoming", "administered_date": local_today().isoformat()})
    assert r.status_code == 422


def test_deleting_a_cow_keeps_the_cooperatives_vet_records():
    h = admin_login()
    f = new_farmer(h)
    me = farmer_login(f["farmer_uid"])
    cow = new_cow(h, f["id"])
    rem = new_reminder(h, f["id"], cow["id"])

    r = client.delete(f"/api/cattle/{cow['id']}", headers=me)
    assert r.status_code == 409 and "open veterinary reminder" in r.json()["detail"]
    assert client.delete(f"/api/cattle/{cow['id']}", headers=h).status_code == 409

    client.put(f"/api/cattle/reminders/{rem['id']}", headers=me, json={"status": "completed"})
    assert client.delete(f"/api/cattle/{cow['id']}", headers=me).status_code == 200
    kept = [r for r in client.get("/api/cattle/reminders", headers=me).json() if r["id"] == rem["id"]]
    assert kept and kept[0]["cattle_id"] is None and kept[0]["status"] == "completed"
    assert "removed from the register" in kept[0]["veterinarian_notes"]


# ----------------------------------------------------------------- bug 6: computed status filter

def test_status_filter_uses_the_status_computed_for_today():
    h = admin_login()
    f = new_farmer(h)
    me = farmer_login(f["farmer_uid"])
    soon = new_reminder(h, f["id"], days=1)
    later = new_reminder(h, f["id"], days=30)
    late = new_reminder(h, f["id"], days=-2)
    done = new_reminder(h, f["id"], days=5)
    client.put(f"/api/cattle/reminders/{done['id']}", headers=h, json={"status": "completed"})
    # The stored status of every one of these is still "upcoming"; make one look stale on purpose.
    db = SessionLocal()
    try:
        db.query(models.CattleReminder).filter_by(id=later["id"]).update({"status": "overdue"})
        db.commit()
    finally:
        db.close()

    def ids(flt):
        r = client.get(f"/api/cattle/reminders?status_filter={flt}", headers=me)
        assert r.status_code == 200, r.text
        return {x["id"] for x in r.json()}

    assert ids("upcoming") == {later["id"]}
    assert ids("due_soon") == {soon["id"]}
    assert ids("overdue") == {late["id"]}
    assert ids("completed") == {done["id"]}
    assert ids("open") == {soon["id"], later["id"], late["id"]}
    assert ids("due_soon,overdue") == {soon["id"], late["id"]}
    assert client.get("/api/cattle/reminders?status_filter=soonish", headers=me).status_code == 422


# ----------------------------------------------------------------- bug 7: tags are unique everywhere

def test_tag_numbers_are_unique_across_cooperatives_without_leaking_details():
    h, h2 = admin_login(), other_coop_admin()
    foreign = new_cow(h2, new_farmer(h2)["id"])
    fid = new_farmer(h)["id"]
    r = client.post("/api/cattle", headers=h, json={"farmer_id": fid, "tag_number": foreign["tag_number"].lower(),
                                                   "name": "Copy", "breed": "Gir"})
    assert r.status_code == 400 and r.json()["detail"] == "Tag number is already registered."
    assert "Cattle Test Dairy 2" not in r.text and OTHER_COOP not in r.text

    mine = new_cow(h, fid)
    r = client.put(f"/api/cattle/{mine['id']}", headers=h, json={"tag_number": foreign["tag_number"]})
    assert r.status_code == 400 and r.json()["detail"] == "Tag number is already registered."
    same = client.put(f"/api/cattle/{mine['id']}", headers=h, json={"tag_number": mine["tag_number"].lower()})
    assert same.status_code == 200  # re-saving its own tag is fine


# ----------------------------------------------------------------- bug 13 (API side): clearing optional fields

def test_farmer_can_clear_optional_cattle_fields():
    h = admin_login()
    f = new_farmer(h)
    me = farmer_login(f["farmer_uid"])
    cow = new_cow(h, f["id"], health_notes="Limping", age_years=6)
    r = client.put(f"/api/cattle/{cow['id']}", headers=me, json={"age_years": None, "health_notes": ""})
    assert r.status_code == 200, r.text
    assert r.json()["age_years"] is None and r.json()["health_notes"] is None
    r = client.put(f"/api/cattle/{cow['id']}", headers=me, json={"name": "  Ganga  "})
    assert r.json()["name"] == "Ganga" and r.json()["breed"] == "Gir"  # untouched fields are kept
