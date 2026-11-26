"""SMS jobs: vaccination SMS refuses closed reminders / inactive farmers and returns the real job;
cancel only queued jobs; retry only failed jobs within the limit, re-checking the farmer."""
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
COOP = "KMF-SMSJ-T1"
ADMIN = ("smsjt1admin", "SmsjT1pass9")


def admin():
    db = SessionLocal()
    try:
        if not db.query(models.Cooperative).filter_by(code=COOP).first():
            coop = models.Cooperative(name="SMS Jobs Test Dairy", code=COOP, locality="Test", contact_phone="08182-000000")
            db.add(coop)
            db.flush()
            db.add(models.AdminUser(cooperative_id=coop.id, username=ADMIN[0], email="smsjt1@example.com",
                                    full_name="SMSJ T1 Admin", password_hash=hash_password(ADMIN[1]), is_active=True))
            db.commit()
    finally:
        db.close()
    r = client.post("/api/auth/admin/login", json={"cooperative_code": COOP, "username_or_email": ADMIN[0], "password": ADMIN[1]})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def phone():
    return f"9{uuid.uuid4().int % 10**9:09d}"


def new_farmer(h):
    r = client.post("/api/farmers", headers=h, json={
        "farmer_uid": f"SJ-{uuid.uuid4().hex[:8].upper()}", "full_name": "SMS Job Farmer",
        "village": f"Job Village {uuid.uuid4().hex[:6]}", "phone": phone(), "initial_pin": "5826"})
    assert r.status_code == 201, r.text
    return r.json()


def new_reminder(h, farmer_id, days=5):
    r = client.post("/api/cattle/reminders", headers=h, json={
        "farmer_id": farmer_id, "title": f"HS vaccine {uuid.uuid4().hex[:6]}", "care_type": "vaccination",
        "due_date": (local_today() + datetime.timedelta(days=days)).isoformat()})
    assert r.status_code == 201, r.text
    return r.json()


def make_job(farmer, status, **extra):
    db = SessionLocal()
    try:
        job = models.SMSNotificationJob(
            cooperative_id=farmer["cooperative_id"], source_type="general", farmer_id=farmer["id"],
            recipient_name=farmer["full_name"], phone_number=farmer["phone"], message_text="Test message",
            status=status, is_mock=True, **extra)
        db.add(job)
        db.commit()
        return job.id
    finally:
        db.close()


def job_row(job_id):
    db = SessionLocal()
    try:
        return db.get(models.SMSNotificationJob, job_id)
    finally:
        db.close()


# ----------------------------------------------------------------- bug 9

def test_vaccination_sms_returns_the_job_it_created():
    h = admin()
    f = new_farmer(h)
    rem = new_reminder(h, f["id"])
    r = client.post(f"/api/sms/reminders/{rem['id']}/send", headers=h)
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["id"] and job["source_type"] == "vaccination" and job["source_id"] == rem["id"]
    assert "is due on" in job["message_text"] and job_row(job["id"]).farmer_id == f["id"]
    again = client.post(f"/api/sms/reminders/{rem['id']}/send", headers=h)
    assert again.status_code == 200 and again.json()["id"] == job["id"]  # same day: not sent twice


def test_vaccination_sms_refuses_closed_reminders_and_inactive_farmers():
    h = admin()
    f = new_farmer(h)
    done, cancelled, open_ = new_reminder(h, f["id"]), new_reminder(h, f["id"]), new_reminder(h, f["id"])
    client.put(f"/api/cattle/reminders/{done['id']}", headers=h, json={"status": "completed"})
    client.put(f"/api/cattle/reminders/{cancelled['id']}", headers=h, json={"status": "cancelled"})
    r = client.post(f"/api/sms/reminders/{done['id']}/send", headers=h)
    assert r.status_code == 400 and "completed" in r.json()["detail"]
    r = client.post(f"/api/sms/reminders/{cancelled['id']}/send", headers=h)
    assert r.status_code == 400 and "cancelled" in r.json()["detail"]

    assert client.put(f"/api/farmers/{f['id']}", headers=h, json={"is_active": False}).status_code == 200
    r = client.post(f"/api/sms/reminders/{open_['id']}/send", headers=h)
    assert r.status_code == 400 and "deactivated" in r.json()["detail"]


def test_overdue_reminder_sms_says_was_due():
    h = admin()
    rem = new_reminder(h, new_farmer(h)["id"], days=-3)
    r = client.post(f"/api/sms/reminders/{rem['id']}/send", headers=h)
    assert r.status_code == 200 and "was due on" in r.json()["message_text"]


# ----------------------------------------------------------------- bug 10

def test_only_queued_jobs_can_be_cancelled():
    h = admin()
    f = new_farmer(h)
    for state in ("submitted", "sent", "delivered", "failed", "cancelled"):
        jid = make_job(f, state)
        r = client.post(f"/api/sms/jobs/{jid}/cancel", headers=h)
        assert r.status_code == 409, (state, r.text)
        assert job_row(jid).status == state
    jid = make_job(f, "queued")
    r = client.post(f"/api/sms/jobs/{jid}/cancel", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"


def test_only_failed_jobs_within_the_limit_are_retried():
    h = admin()
    f = new_farmer(h)
    for state in ("queued", "submitted", "sent", "delivered", "cancelled"):
        jid = make_job(f, state)
        r = client.post(f"/api/sms/jobs/{jid}/retry", headers=h)
        assert r.status_code == 409, (state, r.text)
        assert job_row(jid).status == state
    exhausted = make_job(f, "failed", retry_count=3, max_retries=3)
    assert client.post(f"/api/sms/jobs/{exhausted}/retry", headers=h).status_code == 409

    jid = make_job(f, "failed", retry_count=1)
    r = client.post(f"/api/sms/jobs/{jid}/retry", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "submitted" and r.json()["retry_count"] == 2


def test_retry_rechecks_the_farmer_and_uses_their_current_number():
    h = admin()
    f = new_farmer(h)
    jid = make_job(f, "failed")
    new_phone = phone()
    assert client.put(f"/api/farmers/{f['id']}", headers=h, json={"phone": new_phone}).status_code == 200
    r = client.post(f"/api/sms/jobs/{jid}/retry", headers=h)
    assert r.status_code == 200, r.text
    assert job_row(jid).phone_number == new_phone

    off = make_job(f, "failed")
    client.put(f"/api/farmers/{f['id']}", headers=h, json={"sms_enabled": False})
    r = client.post(f"/api/sms/jobs/{off}/retry", headers=h)
    assert r.status_code == 400 and "SMS off" in r.json()["detail"]
    assert job_row(off).status == "failed"

    client.put(f"/api/farmers/{f['id']}", headers=h, json={"sms_enabled": True, "is_active": False})
    r = client.post(f"/api/sms/jobs/{off}/retry", headers=h)
    assert r.status_code == 400 and "deactivated" in r.json()["detail"]


def test_retry_of_a_reminder_sms_after_the_reminder_was_completed_is_refused():
    h = admin()
    f = new_farmer(h)
    rem = new_reminder(h, f["id"])
    jid = make_job(f, "failed", source_id=rem["id"])
    db = SessionLocal()
    try:
        db.query(models.SMSNotificationJob).filter_by(id=jid).update({"source_type": "vaccination"})
        db.commit()
    finally:
        db.close()
    client.put(f"/api/cattle/reminders/{rem['id']}", headers=h, json={"status": "completed"})
    r = client.post(f"/api/sms/jobs/{jid}/retry", headers=h)
    assert r.status_code == 400 and "completed" in r.json()["detail"]
