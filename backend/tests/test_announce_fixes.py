"""Announcements / schemes: strict request fields, audience targeting, publish state and dates decide
who is notified (in-app and SMS), and unpublishing / deleting withdraws unread notifications."""
import datetime
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.security import hash_password
from app.timeutil import local_today

client = TestClient(app)
COOP = "KMF-ANN-T1"
ADMIN = ("annt1admin", "AnnT1pass9")


def admin():
    db = SessionLocal()
    try:
        if not db.query(models.Cooperative).filter_by(code=COOP).first():
            coop = models.Cooperative(name="Announcement Test Dairy", code=COOP, locality="Test", contact_phone="0000000000")
            db.add(coop)
            db.flush()
            db.add(models.AdminUser(cooperative_id=coop.id, username=ADMIN[0], email="annt1@example.com",
                                    full_name="Ann T1 Admin", password_hash=hash_password(ADMIN[1]), is_active=True))
            db.commit()
    finally:
        db.close()
    r = client.post("/api/auth/admin/login", json={"cooperative_code": COOP, "username_or_email": ADMIN[0], "password": ADMIN[1]})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def new_farmer(h, village, sms=True):
    r = client.post("/api/farmers", headers=h, json={
        "farmer_uid": f"AN-{uuid.uuid4().hex[:8].upper()}", "full_name": "Ann Farmer", "village": village,
        "phone": f"9{uuid.uuid4().int % 10**9:09d}", "initial_pin": "5826"})
    assert r.status_code == 201, r.text
    f = r.json()
    if not sms:
        assert client.put(f"/api/farmers/{f['id']}", headers=h, json={"sms_enabled": False}).status_code == 200
    return f


def login(f):
    r = client.post("/api/auth/farmer/login", json={"cooperative_code": COOP, "farmer_uid_or_phone": f["farmer_uid"], "pin": "5826"})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def notes_about(f, title):
    return [n for n in client.get("/api/notifications", headers=login(f)).json() if title in n["title"]]


def sms_jobs(h, announcement_id):
    jobs = client.get("/api/sms/jobs?source_type=announcement&limit=1000", headers=h).json()
    return [j for j in jobs if j["source_id"] == announcement_id]


def create(h, **fields):
    body = {"title": f"Scheme {uuid.uuid4().hex[:8]}", "content": "Subsidy for crossbred cows.", **fields}
    r = client.post("/api/announcements", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


# ----------------------------------------------------------------- bug 2: field names

def test_misnamed_or_unknown_fields_are_rejected_not_dropped():
    h = admin()
    for wrong in ({"send_sms": True}, {"expires_at": "2030-01-01T23:59:59"}, {"contact_person": "Secretary"},
                  {"reference_link": "https://x.test"}, {"eligibility_criteria": "small farmers"}, {"benefits": "Rs 25,000"}):
        r = client.post("/api/announcements", headers=h, json={"title": "T", "content": "C", **wrong})
        assert r.status_code == 422, (wrong, r.text)
        assert next(iter(wrong)) in r.text


def test_scheme_details_are_saved_under_the_api_names():
    h = admin()
    expiry = (local_today() + datetime.timedelta(days=30)).isoformat()
    a = create(h, sms_notify=True, expiry_date=expiry, contact_info="Society Secretary 08182-249012",
               official_link="https://ahvs.karnataka.gov.in", category="subsidy")
    assert a["sms_notify"] is True and a["expiry_date"] == expiry
    assert a["contact_info"] == "Society Secretary 08182-249012" and a["official_link"] == "https://ahvs.karnataka.gov.in"

    r = client.post("/api/announcements", headers=h, json={"title": "T", "content": "C", "official_link": "javascript:alert(1)"})
    assert r.status_code == 422
    yesterday = (local_today() - datetime.timedelta(days=1)).isoformat()
    r = client.post("/api/announcements", headers=h, json={"title": "T", "content": "C", "expiry_date": yesterday})
    assert r.status_code == 422


def test_rows_stored_with_null_flags_by_older_versions_do_not_break_the_list():
    h = admin()
    a = create(h, is_published=False)
    db = SessionLocal()
    try:
        db.query(models.Announcement).filter_by(id=a["id"]).update({"is_published": None, "sms_notify": None})
        db.commit()
    finally:
        db.close()
    r = client.get("/api/announcements", headers=h)
    assert r.status_code == 200
    row = next(x for x in r.json() if x["id"] == a["id"])
    assert row["is_published"] is False and row["sms_notify"] is False


def test_put_rejects_null_for_required_fields_and_get_keeps_working():
    h = admin()
    a = create(h)
    for body in ({"title": None}, {"is_published": None}, {"content": None}, {"sms_notify": None},
                 {"publish_date": None}, {"target_audience": None}, {"title": "   "}, {"target_audience": "everyone"},
                 {"expires_at": "2030-01-01"}):
        r = client.put(f"/api/announcements/{a['id']}", headers=h, json=body)
        assert r.status_code == 422, (body, r.text)
    assert client.get("/api/announcements", headers=h).status_code == 200
    # Optional fields may be cleared.
    r = client.put(f"/api/announcements/{a['id']}", headers=h, json={"expiry_date": None, "contact_info": ""})
    assert r.status_code == 200 and r.json()["contact_info"] is None


# ----------------------------------------------------------------- bug 3: targeting & publish state

def test_audience_must_be_known_and_have_its_target():
    h = admin()
    assert client.post("/api/announcements", headers=h, json={"title": "T", "content": "C", "target_audience": "everyone"}).status_code == 422
    assert client.post("/api/announcements", headers=h, json={"title": "T", "content": "C", "target_audience": "village"}).status_code == 422
    assert client.post("/api/announcements", headers=h, json={"title": "T", "content": "C", "target_audience": "village", "target_village": "  "}).status_code == 422
    assert client.post("/api/announcements", headers=h, json={"title": "T", "content": "C", "target_audience": "individual"}).status_code == 422
    outsider = client.get("/api/farmers", headers={"Authorization": _main_admin()}).json()[0]
    r = client.post("/api/announcements", headers=h, json={"title": "T", "content": "C", "target_audience": "individual",
                                                         "target_farmer_id": outsider["id"]})
    assert r.status_code == 404
    a = create(h, target_audience="village", target_village="  Some   Village ")
    assert a["target_village"] == "Some Village"
    # Changing the audience on update is checked against the combined result.
    r = client.put(f"/api/announcements/{a['id']}", headers=h, json={"target_audience": "individual"})
    assert r.status_code == 422


def _main_admin():
    r = client.post("/api/auth/admin/login", json={"cooperative_code": "KMF-MLN-108", "username_or_email": "admin", "password": "admin123"})
    client.cookies.clear()
    return f"Bearer {r.json()['access_token']}"


def test_village_announcement_reaches_only_that_village_ignoring_case_and_spaces():
    h = admin()
    village = f"Kere Halli {uuid.uuid4().hex[:6]}"
    a1 = new_farmer(h, village)
    a2 = new_farmer(h, "  " + village.upper().replace(" ", "  ") + " ")
    quiet = new_farmer(h, village.lower(), sms=False)
    outside = new_farmer(h, f"Elsewhere {uuid.uuid4().hex[:6]}")
    ann = create(h, target_audience="village", target_village=village.upper() + "  ", sms_notify=True)

    for f in (a1, a2, quiet):
        assert notes_about(f, ann["title"]), f["village"]
        assert any(x["id"] == ann["id"] for x in client.get("/api/announcements", headers=login(f)).json())
    assert not notes_about(outside, ann["title"])
    assert not any(x["id"] == ann["id"] for x in client.get("/api/announcements", headers=login(outside)).json())

    db = SessionLocal()
    try:
        linked = db.query(models.Notification).join(
            models.AnnouncementNotification, models.AnnouncementNotification.notification_id == models.Notification.id
        ).filter(models.AnnouncementNotification.announcement_id == ann["id"]).all()
        assert linked and all(n.farmer_id is not None for n in linked)  # no broadcast row visible to everyone
    finally:
        db.close()

    texted = {j["farmer_id"] for j in sms_jobs(h, ann["id"])}
    assert texted == {a1["id"], a2["id"]}  # SMS-off farmer gets the in-app copy only


def test_draft_is_announced_when_published_and_unpublish_withdraws_unread():
    h = admin()
    village = f"Draft Village {uuid.uuid4().hex[:6]}"
    reader, ignorer = new_farmer(h, village), new_farmer(h, village)
    ann = create(h, target_audience="village", target_village=village, is_published=False, sms_notify=True)
    assert not notes_about(reader, ann["title"]) and not sms_jobs(h, ann["id"])

    r = client.put(f"/api/announcements/{ann['id']}", headers=h, json={"is_published": True})
    assert r.status_code == 200
    (note,) = notes_about(reader, ann["title"])
    assert notes_about(ignorer, ann["title"])
    assert {j["farmer_id"] for j in sms_jobs(h, ann["id"])} == {reader["id"], ignorer["id"]}
    assert client.put(f"/api/notifications/{note['id']}/read", headers=login(reader)).status_code == 200

    client.put(f"/api/announcements/{ann['id']}", headers=h, json={"is_published": False})
    assert not notes_about(ignorer, ann["title"])           # unread -> withdrawn
    assert [n["is_read"] for n in notes_about(reader, ann["title"])] == [True]  # read -> stays in history

    client.put(f"/api/announcements/{ann['id']}", headers=h, json={"is_published": True})
    assert len(notes_about(ignorer, ann["title"])) == 1
    assert len(sms_jobs(h, ann["id"])) == 2  # republishing never texts the same farmers again


def test_future_announcement_is_announced_on_its_publish_date():
    h = admin()
    f = new_farmer(h, f"Future Village {uuid.uuid4().hex[:6]}")
    tomorrow = local_today() + datetime.timedelta(days=1)
    ann = create(h, target_audience="individual", target_farmer_id=f["id"], publish_date=tomorrow.isoformat(), sms_notify=True)
    assert not notes_about(f, ann["title"]) and not sms_jobs(h, ann["id"])
    assert not any(x["id"] == ann["id"] for x in client.get("/api/announcements", headers=login(f)).json())

    db = SessionLocal()
    try:  # time passes: it was saved yesterday for today
        row = db.get(models.Announcement, ann["id"])
        row.publish_date = local_today()
        row.created_at = row.created_at - datetime.timedelta(days=2)
        db.commit()
    finally:
        db.close()
    assert len(notes_about(f, ann["title"])) == 1
    assert len(notes_about(f, ann["title"])) == 1  # delivered once, not on every refresh
    assert [j["farmer_id"] for j in sms_jobs(h, ann["id"])] == [f["id"]]


def test_deleting_an_announcement_withdraws_its_unread_broadcast():
    h = admin()
    f = new_farmer(h, f"Broadcast Village {uuid.uuid4().hex[:6]}")
    ann = create(h)  # audience: all -> one shared notification
    (note,) = notes_about(f, ann["title"])
    assert note["farmer_id"] is None
    assert client.delete(f"/api/announcements/{ann['id']}", headers=h).status_code == 204
    assert not notes_about(f, ann["title"])
    db = SessionLocal()
    try:
        assert db.query(models.AnnouncementNotification).filter_by(announcement_id=ann["id"]).count() == 0
        assert db.get(models.Notification, note["id"]) is None
    finally:
        db.close()


def test_editing_the_text_updates_the_notification():
    h = admin()
    f = new_farmer(h, f"Edit Village {uuid.uuid4().hex[:6]}")
    ann = create(h, target_audience="individual", target_farmer_id=f["id"])
    new_title = f"Renamed {uuid.uuid4().hex[:6]}"
    assert client.put(f"/api/announcements/{ann['id']}", headers=h, json={"title": new_title}).status_code == 200
    assert notes_about(f, new_title) and not notes_about(f, ann["title"])
