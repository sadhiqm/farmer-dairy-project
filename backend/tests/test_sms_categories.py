"""SMS broadcasts: audience safety, categories (scheme / vaccination camp / cooperative notice), notifications."""
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
COOP = "KMF-MLN-108"


def admin():
    r = client.post("/api/auth/admin/login", json={"cooperative_code": COOP, "username_or_email": "admin", "password": "admin123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def farmer(uid):
    r = client.post("/api/auth/farmer/login", json={"cooperative_code": COOP, "farmer_uid_or_phone": uid, "pin": "1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_targeted_message_without_target_never_goes_to_everyone():
    h = admin()
    for path in ("/api/sms/preview", "/api/sms/send"):
        r = client.post(path, headers=h, json={"title": "T", "message": "Hello", "target_audience": "individual"})
        assert r.status_code == 422 and "farmer" in r.json()["detail"].lower(), (path, r.text)
        r = client.post(path, headers=h, json={"title": "T", "message": "Hello", "target_audience": "locality", "target_locality": "  "})
        assert r.status_code == 422 and "village" in r.json()["detail"].lower(), (path, r.text)
        r = client.post(path, headers=h, json={"title": "T", "message": "Hello", "target_audience": "everyone"})
        assert r.status_code == 422, path


def test_unknown_category_is_rejected():
    r = client.post("/api/sms/preview", headers=admin(), json={"title": "T", "message": "Hi", "category": "spam", "target_audience": "all"})
    assert r.status_code == 422


def test_vaccination_camp_to_one_village_reaches_only_that_village():
    h = admin()
    farmers = client.get("/api/farmers", headers=h).json()
    village = farmers[0]["village"]
    # SMS goes to active farmers who have not opted out of SMS.
    in_village = {f["farmer_uid"] for f in farmers if f["village"] == village and f["is_active"] and f.get("sms_enabled", True)}
    outside = next((f["farmer_uid"] for f in farmers if f["village"] != village and f["is_active"]), None)
    title = f"FMD camp {uuid.uuid4().hex[:6]}"

    preview = client.post("/api/sms/preview", headers=h, json={
        "title": title, "message": "Free FMD vaccination camp Saturday 8 AM", "category": "vaccination_camp",
        "target_audience": "locality", "target_locality": village})
    assert preview.status_code == 200 and preview.json()["recipient_count"] == len(in_village)

    sent = client.post("/api/sms/send", headers=h, json={
        "title": title, "message": "Free FMD vaccination camp Saturday 8 AM", "category": "vaccination_camp",
        "target_audience": "locality", "target_locality": village})
    assert sent.status_code == 201, sent.text
    assert sent.json()["category"] == "vaccination_camp"

    uid = sorted(in_village)[0]
    notes = client.get("/api/notifications", headers=farmer(uid)).json()
    mine = [n for n in notes if title in n["title"]]
    assert mine and mine[0]["title"] == f"Vaccination Camp Alert: {title}" and mine[0]["category"] == "cattle"
    if outside:
        assert not [n for n in client.get("/api/notifications", headers=farmer(outside)).json() if title in n["title"]]


def test_scheme_and_notice_categories_and_history_filter():
    h = admin()
    tag = uuid.uuid4().hex[:6]
    for category, prefix in (("scheme", "Government Scheme"), ("cooperative_notice", "Cooperative Announcement")):
        r = client.post("/api/sms/send", headers=h, json={
            "title": f"{category}-{tag}", "message": f"Message {tag}", "category": category, "target_audience": "all"})
        assert r.status_code == 201, r.text
        titles = [n["title"] for n in client.get("/api/notifications", headers=farmer("DS-FARM-101")).json()]
        assert f"{prefix}: {category}-{tag}" in titles

    schemes = client.get("/api/sms/campaigns?category=scheme", headers=h).json()
    assert schemes and all(c["category"] == "scheme" for c in schemes)
    assert any(c["title"] == f"scheme-{tag}" for c in schemes)
    assert not any(c["title"] == f"cooperative_notice-{tag}" for c in schemes)


def test_default_category_keeps_old_clients_working():
    r = client.post("/api/sms/send", headers=admin(), json={"title": "Legacy", "message": "No category field", "target_audience": "all"})
    assert r.status_code == 201 and r.json()["category"] == "cooperative_notice"


def test_farmers_cannot_broadcast():
    r = client.post("/api/sms/send", headers=farmer("DS-FARM-101"), json={"title": "x", "message": "y", "target_audience": "all"})
    assert r.status_code == 403
