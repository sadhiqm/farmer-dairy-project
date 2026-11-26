"""Role-based access control, checked against every route the app actually serves.

The expected access level of each route is listed explicitly below. If someone adds a route
without deciding who may call it, `test_every_route_has_an_explicit_access_level` fails.
"""
import base64
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app import models
from app.security import create_access_token, hash_password

client = TestClient(app)
COOP = "KMF-MLN-108"

PUBLIC = {
    "GET /api/health", "GET /api/auth/cooperatives", "POST /api/auth/admin/login", "POST /api/auth/farmer/login",
    "POST /api/auth/logout", "GET /api/cattle/breeds", "GET /api/cattle/breeds/{breed_id}",
    "GET /api/cattle/reminders/templates", "GET /api/assistant/suggestions",
    # Twilio delivery webhook: no login, but every request must carry a valid X-Twilio-Signature.
    "POST /api/sms/twilio/status",
}
FARMER_ONLY = {"PUT /api/farmers/me/language"}
# Any signed-in user; these routes scope farmers to their own data internally.
ANY_USER = {
    "GET /api/auth/me", "GET /api/rates/current", "GET /api/rates/calculate",
    "GET /api/milk", "GET /api/milk/summary", "GET /api/milk/today", "GET /api/milk/{collection_id}",
    "GET /api/payments", "GET /api/payments/{settlement_id}",
    "GET /api/cattle/reminders", "PUT /api/cattle/reminders/{reminder_id}",
    "GET /api/cattle", "POST /api/cattle", "GET /api/cattle/{cattle_id}", "PUT /api/cattle/{cattle_id}", "DELETE /api/cattle/{cattle_id}",
    "GET /api/passbook", "GET /api/passbook/pdf", "GET /api/announcements", "POST /api/assistant/chat",
    "GET /api/notifications", "PUT /api/notifications/{notification_id}/read", "POST /api/notifications/read-all",
}


def _deps(dependant, acc):
    for sub in dependant.dependencies:
        if sub.call is not None:
            acc.add(getattr(sub.call, "__name__", str(sub.call)))
        _deps(sub, acc)
    return acc


def actual_routes():
    """{"METHOD /path": access_level} for every API route (handles FastAPI's included-router wrapper)."""
    out = {}
    for r in app.routes:
        if isinstance(r, APIRoute):
            routes, prefix = [r], ""
        else:
            routes, prefix = getattr(getattr(r, "original_router", None), "routes", []), "/api"
        for x in routes:
            if not isinstance(x, APIRoute):
                continue
            deps = _deps(x.dependant, set())
            level = ("ADMIN" if "get_current_admin" in deps else "FARMER" if "get_current_farmer" in deps
                     else "ANY" if "get_current_user_payload" in deps else "PUBLIC")
            for m in x.methods:
                out[f"{m} {prefix}{x.path}"] = level
    return out


ROUTES = actual_routes()
ADMIN_ROUTES = sorted(k for k, v in ROUTES.items() if v == "ADMIN")
PROTECTED = sorted(k for k, v in ROUTES.items() if v != "PUBLIC")


def call(key, headers=None):
    method, path = key.split(" ", 1)
    url = re.sub(r"\{[^}]+\}", "999999", path)
    kwargs = {"headers": headers or {}}
    if method in ("POST", "PUT"):
        kwargs["json"] = {}
    return client.request(method, url, **kwargs)


def login(kind, ident, secret, coop=COOP):
    if kind == "admin":
        r = client.post("/api/auth/admin/login", json={"cooperative_code": coop, "username_or_email": ident, "password": secret})
    else:
        r = client.post("/api/auth/farmer/login", json={"cooperative_code": coop, "farmer_uid_or_phone": ident, "pin": secret})
    assert r.status_code == 200, r.text
    client.cookies.clear()  # use Bearer tokens only, so the cookie jar never masks a failure
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_every_route_has_an_explicit_access_level():
    expected = {k: "PUBLIC" for k in PUBLIC} | {k: "FARMER" for k in FARMER_ONLY} | {k: "ANY" for k in ANY_USER}
    unexpected = {k: v for k, v in ROUTES.items() if v != "ADMIN" and expected.get(k) != v}
    missing = sorted(k for k in expected if k not in ROUTES)
    assert not unexpected, f"routes not admin-only and not listed with that access level: {unexpected}"
    assert not missing, f"listed routes that no longer exist: {missing}"
    assert len(ADMIN_ROUTES) >= 25


@pytest.mark.parametrize("key", PROTECTED)
def test_anonymous_requests_are_rejected(key):
    client.cookies.clear()
    assert call(key).status_code == 401, key


@pytest.mark.parametrize("key", ADMIN_ROUTES)
def test_farmers_cannot_use_admin_routes(key):
    farmer = login("farmer", "DS-FARM-101", "1234")
    assert call(key, farmer).status_code == 403, key


def test_admin_cannot_use_farmer_only_route():
    admin = login("admin", "admin", "admin123")
    assert client.put("/api/farmers/me/language?language=kn", headers=admin).status_code == 403


def test_deactivated_farmer_loses_access_immediately():
    admin = login("admin", "admin", "admin123")
    uid = f"RBAC-{datetime.datetime.now().strftime('%H%M%S%f')}"
    created = client.post("/api/farmers", headers=admin, json={
        "farmer_uid": uid, "full_name": "Temp Farmer", "phone": f"9{datetime.datetime.now().strftime('%H%M%S%f')[:9]}", "village": "Hosahalli", "initial_pin": "2468"})
    assert created.status_code == 201, created.text
    farmer = login("farmer", uid, "2468")
    assert client.get("/api/milk", headers=farmer).status_code == 200
    assert client.put(f"/api/farmers/{created.json()['id']}", headers=admin, json={"is_active": False}).status_code == 200
    # Same, still-unexpired token: every kind of route now refuses it.
    for key in ("GET /api/milk", "GET /api/passbook", "GET /api/payments", "GET /api/cattle", "GET /api/notifications", "GET /api/auth/me"):
        assert call(key, farmer).status_code == 401, key


def _second_cooperative_admin():
    db = SessionLocal()
    try:
        coop = db.query(models.Cooperative).filter_by(code="KMF-RBAC-99").first()
        if not coop:
            coop = models.Cooperative(name="RBAC Test Dairy", code="KMF-RBAC-99", locality="Test", contact_phone="0000000000")
            db.add(coop)
            db.flush()
            db.add(models.AdminUser(cooperative_id=coop.id, username="rbacadmin", email="rbac@example.com",
                                    full_name="RBAC Admin", password_hash=hash_password("rbacpass99"), is_active=True))
            db.commit()
    finally:
        db.close()
    return login("admin", "rbacadmin", "rbacpass99", coop="KMF-RBAC-99")


def test_admins_are_isolated_to_their_own_cooperative():
    main = login("admin", "admin", "admin123")
    other = _second_cooperative_admin()
    farmer = client.get("/api/farmers", headers=main).json()[0]
    collection = client.get("/api/milk?limit=1", headers=main).json()[0]
    assert client.get("/api/farmers", headers=other).json() == []
    assert client.get(f"/api/farmers/{farmer['id']}", headers=other).status_code == 404
    assert client.get(f"/api/milk/{collection['id']}", headers=other).status_code == 404
    assert client.get(f"/api/passbook?farmer_id={farmer['id']}", headers=other).status_code == 404
    assert client.get(f"/api/passbook/pdf?farmer_id={farmer['id']}", headers=other).status_code == 404
    assert client.put(f"/api/milk/{collection['id']}", headers=other, json={"quantity_litres": 1, "reason": "cross tenant"}).status_code == 404
    assert client.post("/api/payments/settle", headers=other, json={"farmer_id": farmer["id"], "period_start": "2020-01-01", "period_end": "2030-01-01"}).status_code == 404
    assert client.get("/api/payments", headers=other).json() == []
    assert client.get("/api/reports/summary", headers=other).json()["total_farmers"] == 0


def _b64(obj):
    return base64.urlsafe_b64encode(json.dumps(obj, separators=(",", ":")).encode()).decode().rstrip("=")


def test_forged_and_expired_tokens_are_rejected():
    farmer = login("farmer", "DS-FARM-101", "1234")
    header_b64, payload_b64, sig = farmer["Authorization"].split(" ")[1].split(".")
    payload = json.loads(base64.urlsafe_b64decode(payload_b64 + "=" * (-len(payload_b64) % 4)))
    # Privilege escalation attempt: same signature, role changed to admin.
    forged = f"{header_b64}.{_b64({**payload, 'role': 'admin'})}.{sig}"
    assert client.get("/api/reports/summary", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    # Unsigned token ("alg": "none").
    unsigned = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64({**payload, 'role': 'admin'})}."
    assert client.get("/api/reports/summary", headers={"Authorization": f"Bearer {unsigned}"}).status_code == 401
    # Expired token with a valid signature.
    expired = create_access_token({k: v for k, v in payload.items() if k != "exp"}, expires_delta=datetime.timedelta(minutes=-1))
    assert client.get("/api/milk", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    # Garbage.
    assert client.get("/api/milk", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401
