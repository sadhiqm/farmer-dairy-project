"""Notifications: every farmer of a broadcast gets the in-app copy (SMS opt-out or not), broadcast
rows are read per farmer, admins never change farmers' read state, one SMS per shared phone."""
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.security import hash_password

client = TestClient(app)
COOP = "KMF-NOTIF-T1"
ADMIN = ("notift1admin", "NotifT1pass9")


def admin():
    db = SessionLocal()
    try:
        if not db.query(models.Cooperative).filter_by(code=COOP).first():
            coop = models.Cooperative(name="Notification Test Dairy", code=COOP, locality="Test", contact_phone="0000000000")
            db.add(coop)
            db.flush()
            db.add(models.AdminUser(cooperative_id=coop.id, username=ADMIN[0], email="notift1@example.com",
                                    full_name="Notif T1 Admin", password_hash=hash_password(ADMIN[1]), is_active=True))
            db.commit()
    finally:
        db.close()
    r = client.post("/api/auth/admin/login", json={"cooperative_code": COOP, "username_or_email": ADMIN[0], "password": ADMIN[1]})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def phone():
    return f"9{uuid.uuid4().int % 10**9:09d}"


def new_farmer(h, village, sms=True):
    r = client.post("/api/farmers", headers=h, json={
        "farmer_uid": f"NT-{uuid.uuid4().hex[:8].upper()}", "full_name": "Notif Farmer", "village": village,
        "phone": phone(), "initial_pin": "5826"})
    assert r.status_code == 201, r.text
    f = r.json()
    if not sms:
        assert client.put(f"/api/farmers/{f['id']}", headers=h, json={"sms_enabled": False}).status_code == 200
    return f


def raw_farmer(cooperative_id, village, phone_number):
    """Rows the API would refuse today (bad / shared numbers) but older data can contain."""
    db = SessionLocal()
    try:
        f = models.Farmer(cooperative_id=cooperative_id, farmer_uid=f"NR-{uuid.uuid4().hex[:8].upper()}",
                          full_name="Legacy Farmer", phone=phone_number, village=village, is_active=True, sms_enabled=True)
        db.add(f)
        db.flush()
        db.add(models.FarmerAccount(farmer_id=f.id, pin_hash=hash_password("5826")))
        db.commit()
        return {"id": f.id, "farmer_uid": f.farmer_uid}
    finally:
        db.close()


def login(f):
    r = client.post("/api/auth/farmer/login", json={"cooperative_code": COOP, "farmer_uid_or_phone": f["farmer_uid"], "pin": "5826"})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def notes(f, title):
    return [n for n in client.get("/api/notifications", headers=login(f)).json() if title in n["title"]]


def campaign_jobs(campaign_id):
    db = SessionLocal()
    try:
        return db.query(models.SMSNotificationJob).filter_by(campaign_id=campaign_id).all()
    finally:
        db.close()


def test_in_app_copy_reaches_farmers_without_sms():
    h = admin()
    village = f"Notif Village {uuid.uuid4().hex[:6]}"
    texted = new_farmer(h, village)
    opted_out = new_farmer(h, village, sms=False)
    coop_id = texted["cooperative_id"]
    bad_number = raw_farmer(coop_id, village, "12345")
    title = f"Camp {uuid.uuid4().hex[:6]}"

    preview = client.post("/api/sms/preview", headers=h, json={
        "title": title, "message": "Camp on Saturday", "target_audience": "locality", "target_locality": village.lower()})
    assert preview.status_code == 200
    assert preview.json()["recipient_count"] == 1 and preview.json()["in_app_recipient_count"] == 3

    r = client.post("/api/sms/send", headers=h, json={
        "title": title, "message": "Camp on Saturday", "category": "vaccination_camp",
        "target_audience": "locality", "target_locality": f"  {village.upper()} "})
    assert r.status_code == 201, r.text
    assert r.json()["recipient_count"] == 1
    assert [j.farmer_id for j in campaign_jobs(r.json()["id"])] == [texted["id"]]
    for f in (texted, opted_out, bad_number):
        assert len(notes(f, title)) == 1, f


def test_broadcast_with_nobody_reachable_by_sms_still_notifies_in_app():
    h = admin()
    village = f"Quiet Village {uuid.uuid4().hex[:6]}"
    only = new_farmer(h, village, sms=False)
    title = f"Notice {uuid.uuid4().hex[:6]}"
    r = client.post("/api/sms/send", headers=h, json={
        "title": title, "message": "Office closed Monday", "target_audience": "locality", "target_locality": village})
    assert r.status_code == 201, r.text
    assert r.json()["recipient_count"] == 0 and "No SMS sent" in r.json()["delivery_status"]
    assert notes(only, title)


def test_two_farmers_sharing_a_phone_get_one_sms():
    h = admin()
    village = f"Family Village {uuid.uuid4().hex[:6]}"
    first = new_farmer(h, village)
    shared = next(f for f in client.get("/api/farmers", headers=h).json() if f["id"] == first["id"])["phone"]
    second = raw_farmer(first["cooperative_id"], village, f"+91 {shared[:5]} {shared[5:]}")
    title = f"Family {uuid.uuid4().hex[:6]}"
    r = client.post("/api/sms/send", headers=h, json={
        "title": title, "message": "Bonus credited", "target_audience": "locality", "target_locality": village})
    assert r.status_code == 201 and r.json()["recipient_count"] == 1
    jobs = campaign_jobs(r.json()["id"])
    assert len(jobs) == 1 and jobs[0].phone_number == shared
    assert notes(first, title) and notes(second, title)  # both still see it in the app


def test_broadcast_notifications_are_read_per_farmer():
    h = admin()
    village = f"Read Village {uuid.uuid4().hex[:6]}"
    a, b = new_farmer(h, village), new_farmer(h, village)
    ann = client.post("/api/announcements", headers=h, json={"title": f"AGM {uuid.uuid4().hex[:6]}", "content": "Annual meeting"})
    assert ann.status_code == 201
    title = ann.json()["title"]
    (note_a,) = notes(a, title)
    assert note_a["farmer_id"] is None and note_a["is_read"] is False

    assert client.put(f"/api/notifications/{note_a['id']}/read", headers=login(a)).status_code == 200
    assert client.put(f"/api/notifications/{note_a['id']}/read", headers=login(a)).status_code == 200  # idempotent
    assert notes(a, title)[0]["is_read"] is True
    assert notes(b, title)[0]["is_read"] is False  # A reading it does not read it for B

    assert client.post("/api/notifications/read-all", headers=login(b)).status_code == 200
    assert notes(b, title)[0]["is_read"] is True


def test_admin_read_calls_never_touch_farmers_read_state():
    h = admin()
    f = new_farmer(h, f"Admin Village {uuid.uuid4().hex[:6]}")
    title = f"Personal {uuid.uuid4().hex[:6]}"
    r = client.post("/api/sms/send", headers=h, json={"title": title, "message": "Hi", "target_audience": "individual",
                                                      "target_farmer_id": f["id"]})
    assert r.status_code == 201
    (note,) = notes(f, title)
    assert client.post("/api/notifications/read-all", headers=h).status_code == 200
    assert client.put(f"/api/notifications/{note['id']}/read", headers=h).status_code == 200
    assert notes(f, title)[0]["is_read"] is False


def test_oversized_sms_is_rejected_before_anything_is_sent():
    h = admin()
    for path in ("/api/sms/preview", "/api/sms/send"):
        r = client.post(path, headers=h, json={"title": "Long", "message": "x" * 20000, "target_audience": "all"})
        assert r.status_code == 422, path


def test_farmer_cannot_read_other_farmers_or_other_cooperatives_notifications():
    h = admin()
    village = f"Private Village {uuid.uuid4().hex[:6]}"
    a, b = new_farmer(h, village), new_farmer(h, village)
    title = f"Only A {uuid.uuid4().hex[:6]}"
    client.post("/api/sms/send", headers=h, json={"title": title, "message": "x", "target_audience": "individual", "target_farmer_id": a["id"]})
    (note,) = notes(a, title)
    assert client.put(f"/api/notifications/{note['id']}/read", headers=login(b)).status_code == 404
    main = client.post("/api/auth/farmer/login", json={"cooperative_code": "KMF-MLN-108", "farmer_uid_or_phone": "DS-FARM-101", "pin": "1234"})
    client.cookies.clear()
    other_coop = {"Authorization": f"Bearer {main.json()['access_token']}"}
    assert client.put(f"/api/notifications/{note['id']}/read", headers=other_coop).status_code == 404
