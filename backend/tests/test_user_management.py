"""Farmer and staff account lifecycle: create, edit, deactivate (only after dues are cleared),
reactivate, delete (only accounts without history), reset PIN/password, and the safety rules."""
import datetime
import itertools
import os
import random
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from fastapi.testclient import TestClient

from app import models
from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.security import hash_password

client = TestClient(app)
COOP = "KMF-MLN-108"
_days = itertools.count(random.randint(3000, 30000))  # fresh far-past days per run


def admin_login(user="admin", password="admin123", coop=COOP):
    r = client.post("/api/auth/admin/login", json={"cooperative_code": coop, "username_or_email": user, "password": password})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def farmer_login(ident, pin, coop=COOP):
    r = client.post("/api/auth/farmer/login", json={"cooperative_code": coop, "farmer_uid_or_phone": ident, "pin": pin})
    client.cookies.clear()
    return r


def phone():
    return f"9{uuid.uuid4().int % 10**9:09d}"


def new_farmer(h, **overrides):
    body = {"farmer_uid": f"UM-{uuid.uuid4().hex[:8].upper()}", "full_name": "Lifecycle Farmer", "phone": phone(),
            "village": "Hosahalli", "initial_pin": "5826", **overrides}
    r = client.post("/api/farmers", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def record_milk(h, farmer_id):
    day = (datetime.date.today() - datetime.timedelta(days=next(_days))).isoformat()
    r = client.post("/api/milk?allow_duplicate=true", headers=h, json={
        "farmer_id": farmer_id, "collection_date": day, "session": "morning",
        "quantity_litres": 8, "fat_percentage": 4.1, "snf_percentage": 8.5})
    assert r.status_code == 201, r.text
    return day


def deactivate(h, farmer_id):
    return client.put(f"/api/farmers/{farmer_id}", headers=h, json={"is_active": False})


# ============================== farmers ==============================

@pytest.mark.parametrize("field, value, message", [
    ("phone", "12345", "10-digit"),
    ("phone", "5845012345", "10-digit"),
    ("full_name", "   ", "Full name is required"),
    ("village", "", "Village is required"),
    ("farmer_uid", "  ", "Farmer UID is required"),
    ("farmer_uid", "AB CD", "spaces"),
    ("ifsc_code", "SBIN123", "IFSC"),
    ("bank_account_no", "12AB", "9 to 18 digits"),
    ("pin_code", "12345", "6 digits"),
    ("initial_pin", "1111", "less guessable"),
    ("initial_pin", "1234", "less guessable"),
])
def test_farmer_registration_validates_input(field, value, message):
    h = admin_login()
    body = {"farmer_uid": f"UM-{uuid.uuid4().hex[:8].upper()}", "full_name": "X", "phone": phone(),
            "village": "V", "initial_pin": "5826", field: value}
    r = client.post("/api/farmers", headers=h, json=body)
    assert r.status_code == 422 and message in r.text, r.text


def test_registration_normalises_phone_and_bank_details_and_login_accepts_any_phone_format():
    h = admin_login()
    digits = phone()
    f = new_farmer(h, phone=f"+91 {digits[:5]}-{digits[5:]}", ifsc_code="sbin 0001234", bank_account_no="1234 5678 9012")
    assert f["phone"] == digits and f["ifsc_code"] == "SBIN0001234" and f["bank_account_no"] == "123456789012"
    for typed in (digits, f"+91 {digits[:5]} {digits[5:]}", f"0{digits}"):
        assert farmer_login(typed, "5826").status_code == 200, typed


def test_duplicate_phone_and_uid_are_rejected():
    h = admin_login()
    first = new_farmer(h)
    r = client.post("/api/farmers", headers=h, json={"farmer_uid": f"UM-{uuid.uuid4().hex[:8]}", "full_name": "Y",
                                                       "phone": first["phone"], "village": "V", "initial_pin": "5826"})
    assert r.status_code == 409 and first["farmer_uid"] in r.json()["detail"]
    r = client.post("/api/farmers", headers=h, json={"farmer_uid": first["farmer_uid"].lower(), "full_name": "Y",
                                                       "phone": phone(), "village": "V", "initial_pin": "5826"})
    assert r.status_code == 400 and "already exists" in r.json()["detail"]
    # Editing another farmer onto the same number is also refused.
    second = new_farmer(h)
    r = client.put(f"/api/farmers/{second['id']}", headers=h, json={"phone": first["phone"]})
    assert r.status_code == 409


def test_uid_used_by_another_cooperative_gives_a_clean_error_not_a_crash():
    db = SessionLocal()
    try:
        coop = models.Cooperative(name="Other Dairy", code=f"OTH-{uuid.uuid4().hex[:6].upper()}", locality="X", contact_phone="0")
        db.add(coop)
        db.flush()
        uid = f"UM-OTHER-{uuid.uuid4().hex[:6].upper()}"
        db.add(models.Farmer(cooperative_id=coop.id, farmer_uid=uid, full_name="Z", phone=phone(), village="V"))
        db.commit()
    finally:
        db.close()
    r = client.post("/api/farmers", headers=admin_login(), json={"farmer_uid": uid, "full_name": "Y", "phone": phone(),
                                                                   "village": "V", "initial_pin": "5826"})
    assert r.status_code == 400 and "already in use" in r.json()["detail"] and "Other Dairy" not in r.text


def test_deactivation_requires_billing_and_payment_to_be_cleared():
    h = admin_login()
    f = new_farmer(h)
    fid = f["id"]
    day = record_milk(h, fid)

    # 1. Milk not billed yet -> blocked.
    c = client.get(f"/api/farmers/{fid}/clearance", headers=h).json()
    assert c["can_deactivate"] is False and c["unbilled_records"] == 1 and c["unbilled_amount"] > 0
    r = deactivate(h, fid)
    assert r.status_code == 409 and "not billed" in r.json()["detail"]

    # 2. Billed but not paid -> blocked by the open bill.
    bill = client.post("/api/payments/settle", headers=h, json={"farmer_id": fid, "period_start": day, "period_end": day}).json()
    c = client.get(f"/api/farmers/{fid}/clearance", headers=h).json()
    assert c["unbilled_records"] == 0 and [b["id"] for b in c["open_bills"]] == [bill["id"]]
    assert deactivate(h, fid).status_code == 409

    # 3. On hold / failed still block.
    client.put(f"/api/payments/{bill['id']}", headers=h, json={"status": "on_hold", "note": "Bank details being verified"})
    r = deactivate(h, fid)
    assert r.status_code == 409 and "on hold" in r.json()["detail"]

    # 4. Paid -> allowed; nothing else changed by the refused attempts.
    client.put(f"/api/payments/{bill['id']}", headers=h, json={"status": "approved", "note": "verified"})
    paid = client.put(f"/api/payments/{bill['id']}", headers=h, json={"status": "completed", "payment_mode": "Cash Settlement"})
    assert paid.status_code == 200, paid.text
    assert client.get(f"/api/farmers/{fid}/clearance", headers=h).json()["can_deactivate"] is True
    r = deactivate(h, fid)
    assert r.status_code == 200 and r.json()["is_active"] is False

    # Deactivated: cannot log in, cannot get new milk, cannot be deleted (has a ledger).
    assert farmer_login(f["farmer_uid"], "5826").status_code == 403
    r = client.post("/api/milk", headers=h, json={"farmer_id": fid, "collection_date": day, "session": "evening",
                                                   "quantity_litres": 5, "fat_percentage": 4, "snf_percentage": 8.5})
    assert r.status_code == 400
    r = client.delete(f"/api/farmers/{fid}", headers=h)
    assert r.status_code == 409 and "Deactivate" in r.json()["detail"]

    # Reactivate: can log in again with the same PIN.
    assert client.put(f"/api/farmers/{fid}", headers=h, json={"is_active": True}).json()["is_active"] is True
    assert farmer_login(f["farmer_uid"], "5826").status_code == 200


def test_cancelled_bill_puts_milk_back_to_unbilled_and_blocks_again():
    h = admin_login()
    f = new_farmer(h)
    day = record_milk(h, f["id"])
    bill = client.post("/api/payments/settle", headers=h, json={"farmer_id": f["id"], "period_start": day, "period_end": day}).json()
    client.put(f"/api/payments/{bill['id']}", headers=h, json={"status": "cancelled", "note": "Wrong period, will re-bill"})
    c = client.get(f"/api/farmers/{f['id']}/clearance", headers=h).json()
    assert c["unbilled_records"] == 1 and not c["open_bills"] and c["can_deactivate"] is False


def test_refused_deactivation_does_not_save_other_changes():
    h = admin_login()
    f = new_farmer(h)
    record_milk(h, f["id"])
    r = client.put(f"/api/farmers/{f['id']}", headers=h, json={"full_name": "Changed Name", "is_active": False})
    assert r.status_code == 409
    assert client.get(f"/api/farmers/{f['id']}", headers=h).json()["full_name"] == "Lifecycle Farmer"


def test_deactivated_farmers_number_can_be_reused_but_not_by_two_active_farmers():
    h = admin_login()
    old = new_farmer(h)
    assert deactivate(h, old["id"]).status_code == 200            # no milk, no bills: allowed
    new = new_farmer(h, phone=old["phone"], initial_pin="7391")   # family member takes over the number
    r = farmer_login(old["phone"], "7391")
    assert r.status_code == 200 and r.json()["farmer_uid"] == new["farmer_uid"]
    assert farmer_login(old["phone"], "5826").status_code == 403  # old member's PIN -> their (inactive) account
    r = client.put(f"/api/farmers/{old['id']}", headers=h, json={"is_active": True})
    assert r.status_code == 409 and new["farmer_uid"] in r.json()["detail"]


def test_delete_only_for_farmers_without_history_and_removes_their_data():
    h = admin_login()
    f = new_farmer(h)
    me = farmer_login(f["farmer_uid"], "5826")
    token = {"Authorization": f"Bearer {me.json()['access_token']}"}
    cow = client.post("/api/cattle", headers=token, json={"name": "Gowri", "tag_number": f"T-{uuid.uuid4().hex[:6]}",
                                                         "breed": "Hallikar", "age_years": 3})
    assert cow.status_code in (200, 201), cow.text
    r = client.delete(f"/api/farmers/{f['id']}", headers=h)
    assert r.status_code == 200 and f["farmer_uid"] in r.json()["message"]
    assert client.get(f"/api/farmers/{f['id']}", headers=h).status_code == 404
    assert client.get("/api/cattle", headers=token).status_code == 401  # session of a deleted farmer is dead
    db = SessionLocal()
    try:
        assert db.query(models.Cattle).filter_by(farmer_id=f["id"]).count() == 0
        assert db.query(models.Notification).filter_by(farmer_id=f["id"]).count() == 0
        assert db.query(models.FarmerAccount).filter_by(farmer_id=f["id"]).count() == 0
    finally:
        db.close()

    with_milk = new_farmer(h)
    record_milk(h, with_milk["id"])
    assert client.delete(f"/api/farmers/{with_milk['id']}", headers=h).status_code == 409


def test_reset_pin_rules_and_lockout_is_lifted():
    h = admin_login()
    f = new_farmer(h)
    assert client.post(f"/api/farmers/{f['id']}/reset-pin", headers=h, json={"new_pin": "12"}).status_code == 422
    assert client.post(f"/api/farmers/{f['id']}/reset-pin", headers=h, json={"new_pin": "0000"}).status_code == 422
    for _ in range(settings.LOGIN_MAX_ATTEMPTS):
        farmer_login(f["farmer_uid"], "9999")
    assert farmer_login(f["farmer_uid"], "5826").status_code == 429  # locked out
    r = client.post(f"/api/farmers/{f['id']}/reset-pin", headers=h, json={"new_pin": "6082"})
    assert r.status_code == 200
    assert farmer_login(f["farmer_uid"], "6082").status_code == 200
    assert farmer_login(f["farmer_uid"], "5826").status_code == 401
    me = farmer_login(f["farmer_uid"], "6082").json()["access_token"]
    titles = [n["title"] for n in client.get("/api/notifications", headers={"Authorization": f"Bearer {me}"}).json()]
    assert "Login PIN changed" in titles


def test_pin_lockout_cannot_be_dodged_by_spelling_the_number_differently():
    h = admin_login()
    f = new_farmer(h)
    d = f["phone"]
    spellings = [d, f"+91 {d[:5]} {d[5:]}", f"0{d}", f"{d[:5]}-{d[5:]}", f["farmer_uid"].lower()]
    for typed in spellings[:settings.LOGIN_MAX_ATTEMPTS]:
        assert farmer_login(typed, "9999").status_code == 401, typed
    assert farmer_login(f["farmer_uid"], "5826").status_code == 429  # same account, whatever the spelling


def test_admin_lockout_is_per_account_not_per_address_or_spelling():
    code, h, boss = _fresh_cooperative()
    u = _create_user(h)
    for i in range(settings.LOGIN_MAX_ATTEMPTS):
        ident = u["username"] if i % 2 else u["email"].upper()
        r = client.post("/api/auth/admin/login", headers={"X-Forwarded-For": f"10.0.0.{i}"},
                        json={"cooperative_code": code, "username_or_email": ident, "password": "wrong-guess-1"})
        assert r.status_code == 401
    r = client.post("/api/auth/admin/login", json={"cooperative_code": code, "username_or_email": u["username"], "password": "Milk2024ok"})
    assert r.status_code == 429


def test_default_or_weak_password_login_recommends_a_change():
    r = client.post("/api/auth/admin/login", json={"cooperative_code": COOP, "username_or_email": "admin", "password": "admin123"})
    assert r.status_code == 200 and r.json()["password_change_recommended"] is True
    code, _, boss = _fresh_cooperative()  # bosspass99 passes the strength rules
    r = client.post("/api/auth/admin/login", json={"cooperative_code": code, "username_or_email": boss, "password": "bosspass99"})
    assert r.status_code == 200 and r.json()["password_change_recommended"] is False


def test_farmer_details_can_be_edited_and_sms_opt_out_saved():
    h = admin_login()
    f = new_farmer(h)
    r = client.put(f"/api/farmers/{f['id']}", headers=h, json={"full_name": "  Edited Name ", "sms_enabled": False,
                                                                "ifsc_code": "kara0000123"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["full_name"] == "Edited Name" and body["sms_enabled"] is False and body["ifsc_code"] == "KARA0000123"
    assert client.put(f"/api/farmers/{f['id']}", headers=h, json={"full_name": ""}).status_code == 422


def test_farmer_routes_stay_inside_the_cooperative():
    h = admin_login()
    other = _fresh_cooperative()[1]
    f = new_farmer(h)
    for method, path, body in (("GET", f"/api/farmers/{f['id']}/clearance", None),
                               ("POST", f"/api/farmers/{f['id']}/reset-pin", {"new_pin": "6082"}),
                               ("DELETE", f"/api/farmers/{f['id']}", None),
                               ("PUT", f"/api/farmers/{f['id']}", {"is_active": False})):
        assert client.request(method, path, headers=other, json=body).status_code == 404, path


# ============================== staff ==============================

def _fresh_cooperative():
    """A new cooperative with one administrator, so staff rules are tested in isolation on every run."""
    code = f"UM-{uuid.uuid4().hex[:6].upper()}"
    db = SessionLocal()
    try:
        coop = models.Cooperative(name="Staff Test Dairy", code=code, locality="Test", contact_phone="0")
        db.add(coop)
        db.flush()
        username = f"boss{uuid.uuid4().hex[:6]}"
        db.add(models.AdminUser(cooperative_id=coop.id, username=username, email=f"{username}@example.com",
                                full_name="Boss", role="admin", password_hash=hash_password("bosspass99"), is_active=True))
        db.commit()
    finally:
        db.close()
    return code, admin_login(username, "bosspass99", coop=code), username


def _create_user(h, role="supervisor", **overrides):
    name = f"staff{uuid.uuid4().hex[:6]}"
    body = {"username": name, "email": f"{name}@example.com", "full_name": "Staff Member", "role": role,
            "password": "Milk2024ok", **overrides}
    r = client.post("/api/users", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_admin_creates_staff_and_they_can_log_in_case_insensitively():
    code, h, _ = _fresh_cooperative()
    u = _create_user(h, username="NewStaff" + uuid.uuid4().hex[:4])
    assert u["username"] == u["username"].lower() and u["role"] == "supervisor" and u["is_active"]
    assert admin_login(u["username"].upper(), "Milk2024ok", coop=code)
    listed = client.get("/api/users", headers=h).json()
    assert {x["username"] for x in listed} >= {u["username"]} and sum(x["is_self"] for x in listed) == 1


@pytest.mark.parametrize("field, value, message", [
    ("username", "ab", "Username must be"),
    ("username", "bad name", "Username must be"),
    ("email", "not-an-email", "valid email"),
    ("password", "short1", "8 to 128"),
    ("password", "allletters", "letter and one digit"),
    ("role", "owner", "role"),
    ("full_name", " ", "Full name is required"),
])
def test_staff_creation_validates_input(field, value, message):
    _, h, _ = _fresh_cooperative()
    name = f"staff{uuid.uuid4().hex[:6]}"
    body = {"username": name, "email": f"{name}@example.com", "full_name": "S", "role": "supervisor",
            "password": "Milk2024ok", field: value}
    r = client.post("/api/users", headers=h, json=body)
    assert r.status_code == 422 and message in r.text, r.text


def test_password_containing_username_and_duplicates_are_rejected():
    _, h, _ = _fresh_cooperative()
    u = _create_user(h)
    name = f"staff{uuid.uuid4().hex[:6]}"
    r = client.post("/api/users", headers=h, json={"username": name, "email": f"{name}@x.com", "full_name": "S",
                                                    "password": f"{name}99"})
    assert r.status_code == 422 and "username" in r.json()["detail"]
    r = client.post("/api/users", headers=h, json={"username": u["username"].upper(), "email": f"{name}@x.com",
                                                    "full_name": "S", "password": "Milk2024ok"})
    assert r.status_code == 409 and "Username" in r.json()["detail"]
    r = client.post("/api/users", headers=h, json={"username": name, "email": u["email"].upper(), "full_name": "S",
                                                    "password": "Milk2024ok"})
    assert r.status_code == 409 and "Email" in r.json()["detail"]


def test_supervisors_work_but_cannot_manage_staff_or_delete_farmers():
    code, h, _ = _fresh_cooperative()
    u = _create_user(h)
    sup = admin_login(u["username"], "Milk2024ok", coop=code)
    assert client.get("/api/farmers", headers=sup).status_code == 200
    assert client.get("/api/users", headers=sup).status_code == 403
    assert client.post("/api/users", headers=sup, json={}).status_code == 403
    farmer = new_farmer(h)
    assert client.delete(f"/api/farmers/{farmer['id']}", headers=sup).status_code == 403
    me = client.get("/api/auth/me", headers=sup).json()
    assert me["admin_role"] == "supervisor"


def test_nobody_can_lock_themselves_out_and_one_admin_always_remains():
    _, h, boss = _fresh_cooperative()
    me = next(x for x in client.get("/api/users", headers=h).json() if x["is_self"])
    assert client.put(f"/api/users/{me['id']}", headers=h, json={"is_active": False}).status_code == 409
    assert client.put(f"/api/users/{me['id']}", headers=h, json={"role": "supervisor"}).status_code == 409
    assert client.delete(f"/api/users/{me['id']}", headers=h).status_code == 409
    assert client.post(f"/api/users/{me['id']}/reset-password", headers=h, json={"new_password": "Other2024x"}).status_code == 400

    # A second admin can be demoted while the first remains...
    second = _create_user(h, role="admin")
    r = client.put(f"/api/users/{second['id']}", headers=h, json={"role": "supervisor"})
    assert r.status_code == 200 and r.json()["role"] == "supervisor"


def test_last_admin_cannot_be_removed_by_another_admin():
    code, h, boss = _fresh_cooperative()
    other = _create_user(h, role="admin")
    other_h = admin_login(other["username"], "Milk2024ok", coop=code)
    boss_row = next(x for x in client.get("/api/users", headers=other_h).json() if x["username"] == boss)
    # other demotes boss -> fine (other is still admin); boss (now supervisor) cannot manage staff any more.
    assert client.put(f"/api/users/{boss_row['id']}", headers=other_h, json={"role": "supervisor"}).status_code == 200
    assert client.get("/api/users", headers=h).status_code == 403
    # other is now the only admin: nobody can deactivate/delete/demote them (they can't act on themselves either).
    assert client.put(f"/api/users/{other['id']}", headers=other_h, json={"is_active": False}).status_code == 409
    db = SessionLocal()
    try:
        from app.account_rules import active_admin_count
        coop_id = db.query(models.Cooperative).filter_by(code=code).one().id
        assert active_admin_count(db, coop_id) == 1
    finally:
        db.close()


def test_deactivated_staff_lose_access_immediately_and_can_be_reactivated():
    code, h, _ = _fresh_cooperative()
    u = _create_user(h)
    sup = admin_login(u["username"], "Milk2024ok", coop=code)
    assert client.put(f"/api/users/{u['id']}", headers=h, json={"is_active": False}).status_code == 200
    assert client.get("/api/farmers", headers=sup).status_code == 401
    r = client.post("/api/auth/admin/login", json={"cooperative_code": code, "username_or_email": u["username"], "password": "Milk2024ok"})
    assert r.status_code == 403
    assert client.put(f"/api/users/{u['id']}", headers=h, json={"is_active": True}).status_code == 200
    assert admin_login(u["username"], "Milk2024ok", coop=code)


def test_staff_with_history_are_deactivated_not_deleted():
    code, h, _ = _fresh_cooperative()
    fresh = _create_user(h)
    assert client.delete(f"/api/users/{fresh['id']}", headers=h).status_code == 200
    worker = _create_user(h)
    worker_h = admin_login(worker["username"], "Milk2024ok", coop=code)
    r = client.post("/api/announcements", headers=worker_h, json={"title": "Meeting", "content": "General body meeting on Sunday"})
    assert r.status_code in (200, 201), r.text
    rows = client.get("/api/users", headers=h).json()
    assert next(x for x in rows if x["id"] == worker["id"])["activity_count"] >= 1
    r = client.delete(f"/api/users/{worker['id']}", headers=h)
    assert r.status_code == 409 and "Deactivate" in r.json()["detail"]


def test_change_own_password_and_admin_reset_with_lockout_lift():
    code, h, boss = _fresh_cooperative()
    r = client.put("/api/users/me/password", headers=h, json={"current_password": "wrong", "new_password": "Fresh2024x"})
    assert r.status_code == 400
    r = client.put("/api/users/me/password", headers=h, json={"current_password": "bosspass99", "new_password": "bosspass99"})
    assert r.status_code == 422
    r = client.put("/api/users/me/password", headers=h, json={"current_password": "bosspass99", "new_password": "weak"})
    assert r.status_code == 422
    assert client.put("/api/users/me/password", headers=h, json={"current_password": "bosspass99", "new_password": "Fresh2024x"}).status_code == 200
    assert admin_login(boss, "Fresh2024x", coop=code)

    u = _create_user(h)
    for _ in range(settings.LOGIN_MAX_ATTEMPTS):
        client.post("/api/auth/admin/login", json={"cooperative_code": code, "username_or_email": u["username"], "password": "nope"})
    locked = client.post("/api/auth/admin/login", json={"cooperative_code": code, "username_or_email": u["username"], "password": "Milk2024ok"})
    assert locked.status_code == 429
    assert client.post(f"/api/users/{u['id']}/reset-password", headers=h, json={"new_password": "short"}).status_code == 422
    assert client.post(f"/api/users/{u['id']}/reset-password", headers=h, json={"new_password": "Reset2024ok"}).status_code == 200
    assert admin_login(u["username"], "Reset2024ok", coop=code)


def test_staff_routes_stay_inside_the_cooperative():
    _, h1, _ = _fresh_cooperative()
    _, h2, _ = _fresh_cooperative()
    u = _create_user(h1)
    assert u["id"] not in {x["id"] for x in client.get("/api/users", headers=h2).json()}
    assert client.put(f"/api/users/{u['id']}", headers=h2, json={"is_active": False}).status_code == 404
    assert client.delete(f"/api/users/{u['id']}", headers=h2).status_code == 404
    assert client.post(f"/api/users/{u['id']}/reset-password", headers=h2, json={"new_password": "Reset2024ok"}).status_code == 404
