"""Twilio SMS gateway: requests sent, errors explained, broadcasts dispatched, delivery reports applied.

Twilio is replaced by an in-process httpx.MockTransport, so these tests never touch the network
and never send a real SMS.
"""
import base64
import os
import sys
import urllib.parse
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import models, sms_service
from app.config import Settings, settings
from app.database import SessionLocal
from app.main import app
from app.routers.sms import _twilio_signature
from app.sms_service import TwilioSMSProvider, apply_delivery_update, to_e164

client = TestClient(app)
COOP = "KMF-MLN-108"
SID = "AC" + "0" * 32
TOKEN = "test-auth-token"
FROM = "+15005550006"
CALLBACK = "https://dairy.example.test/api/sms/twilio/status"


class FakeTwilio:
    """Answers like api.twilio.com; records every request."""

    def __init__(self):
        self.requests = []
        self.fail_numbers = {}       # E.164 -> (http status, twilio code, message)
        self.message_status = {}     # SID -> status returned by GET
        self.counter = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "POST":
            form = dict(urllib.parse.parse_qsl(request.content.decode()))
            if form["To"] in self.fail_numbers:
                http_status, code, message = self.fail_numbers[form["To"]]
                return httpx.Response(http_status, json={"code": code, "message": message, "status": http_status})
            self.counter += 1
            sid = f"SM{uuid.uuid4().hex}"
            self.message_status[sid] = "queued"
            return httpx.Response(201, json={"sid": sid, "status": "queued", "to": form["To"], "error_code": None})
        sid = request.url.path.rsplit("/", 1)[-1].removesuffix(".json")
        if sid not in self.message_status:
            return httpx.Response(404, json={"code": 20404, "message": "not found"})
        state = self.message_status[sid]
        body = {"sid": sid, "status": state, "error_code": 30007 if state == "undelivered" else None,
                "error_message": "Carrier violation" if state == "undelivered" else None}
        return httpx.Response(200, json=body)

    @property
    def transport(self):
        return httpx.MockTransport(self.handler)


@pytest.fixture
def twilio(monkeypatch):
    fake = FakeTwilio()
    monkeypatch.setattr(settings, "SMS_PROVIDER", "twilio")
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", SID)
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "TWILIO_FROM_NUMBER", FROM)
    monkeypatch.setattr(settings, "TWILIO_MESSAGING_SERVICE_SID", "")
    monkeypatch.setattr(settings, "TWILIO_STATUS_CALLBACK_URL", CALLBACK)
    monkeypatch.setattr(sms_service, "HTTP_TRANSPORT", fake.transport)
    return fake


def admin():
    r = client.post("/api/auth/admin/login", json={"cooperative_code": COOP, "username_or_email": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def provider(fake, **kw):
    return TwilioSMSProvider(SID, TOKEN, from_number=FROM, transport=fake.transport, **kw)


# ---------- phone numbers ----------

@pytest.mark.parametrize("raw, expected", [
    ("9845012345", "+919845012345"),
    ("98450 12345", "+919845012345"),
    ("+91 98450-12345", "+919845012345"),
    ("919845012345", "+919845012345"),
    ("09845012345", "+919845012345"),
    ("0091 9845012345", "+919845012345"),
    ("+1 415 555 0100", "+14155550100"),
    ("12345", None),
    ("", None),
    ("not a phone", None),
])
def test_numbers_are_converted_to_e164(raw, expected):
    assert to_e164(raw) == expected


# ---------- provider ----------

def test_send_posts_the_right_request_to_twilio():
    fake = FakeTwilio()
    result = provider(fake, status_callback_url=CALLBACK).send_single("98450 12345", "Namaskara ನಮಸ್ಕಾರ")
    assert result["success"] and result["status"] == "submitted" and result["provider_ref"].startswith("SM")
    assert result["is_mock"] is False
    (req,) = fake.requests
    assert str(req.url) == f"https://api.twilio.com/2010-04-01/Accounts/{SID}/Messages.json"
    assert req.headers["Authorization"] == "Basic " + base64.b64encode(f"{SID}:{TOKEN}".encode()).decode()
    form = dict(urllib.parse.parse_qsl(req.content.decode()))
    assert form == {"To": "+919845012345", "From": FROM, "Body": "Namaskara ನಮಸ್ಕಾರ", "StatusCallback": CALLBACK}


def test_messaging_service_is_used_instead_of_from_number():
    fake = FakeTwilio()
    p = TwilioSMSProvider(SID, TOKEN, from_number=FROM, messaging_service_sid="MG123", transport=fake.transport)
    p.send_single("9845012345", "hi")
    form = dict(urllib.parse.parse_qsl(fake.requests[0].content.decode()))
    assert form["MessagingServiceSid"] == "MG123" and "From" not in form and "StatusCallback" not in form
    assert "service MG123" in p.display_name


@pytest.mark.parametrize("code, hint", [
    (21608, "verify this number"),
    (21408, "Geo permissions"),
    (20003, "TWILIO_AUTH_TOKEN"),
    (21211, "not a valid phone number"),
])
def test_twilio_errors_are_explained(code, hint):
    fake = FakeTwilio()
    fake.fail_numbers["+919845012345"] = (400 if code != 20003 else 401, code, "Twilio said no")
    result = provider(fake).send_single("9845012345", "hi")
    assert result["success"] is False and result["status"] == "failed" and result["provider_ref"] is None
    assert f"Twilio error {code}" in result["error_message"] and hint in result["error_message"]


def test_network_failure_is_reported_not_raised():
    def boom(request):
        raise httpx.ConnectError("no route to host", request=request)
    p = TwilioSMSProvider(SID, TOKEN, from_number=FROM, transport=httpx.MockTransport(boom))
    result = p.send_single("9845012345", "hi")
    assert result["success"] is False and "Could not reach Twilio" in result["error_message"]


def test_invalid_number_is_not_sent():
    fake = FakeTwilio()
    result = provider(fake).send_single("12345", "hi")
    assert result["success"] is False and not fake.requests


def test_fetch_status_maps_twilio_states():
    fake = FakeTwilio()
    p = provider(fake)
    sid = p.send_single("9845012345", "hi")["provider_ref"]
    for twilio_state, ours in (("sent", "sent"), ("delivered", "delivered"), ("undelivered", "failed")):
        fake.message_status[sid] = twilio_state
        report = p.fetch_status(sid)
        assert report["status"] == ours
    assert "30007" in report["error_message"] and "operator" in report["error_message"]


def test_status_never_moves_backwards():
    job = models.SMSNotificationJob(status="submitted")
    assert apply_delivery_update(job, "delivered")
    assert not apply_delivery_update(job, "sent")          # late callback
    assert not apply_delivery_update(job, "failed")        # already final
    assert job.status == "delivered"
    assert not apply_delivery_update(job, "nonsense")


# ---------- configuration ----------

def test_twilio_settings_are_checked_at_startup():
    with pytest.raises(ValidationError, match="TWILIO_ACCOUNT_SID"):
        Settings(_env_file=None, SMS_PROVIDER="twilio")
    with pytest.raises(ValidationError, match="TWILIO_FROM_NUMBER"):
        Settings(_env_file=None, SMS_PROVIDER="twilio", TWILIO_ACCOUNT_SID=SID, TWILIO_AUTH_TOKEN=TOKEN)
    with pytest.raises(ValidationError, match="start with 'AC'"):
        Settings(_env_file=None, SMS_PROVIDER="twilio", TWILIO_ACCOUNT_SID="SK123", TWILIO_AUTH_TOKEN=TOKEN, TWILIO_FROM_NUMBER=FROM)
    with pytest.raises(ValidationError, match="'simulated' or 'twilio'"):
        Settings(_env_file=None, SMS_PROVIDER="fast2sms")
    ok = Settings(_env_file=None, SMS_PROVIDER=" Twilio ", TWILIO_ACCOUNT_SID=SID, TWILIO_AUTH_TOKEN=TOKEN,
                  TWILIO_MESSAGING_SERVICE_SID="MG123")
    assert ok.SMS_PROVIDER == "twilio"
    assert Settings(_env_file=None).SMS_PROVIDER == "simulated"


# ---------- through the API ----------

def _farmer(h, uid="DS-FARM-101"):
    return next(f for f in client.get("/api/farmers", headers=h).json() if f["farmer_uid"] == uid)


def _jobs_of(campaign_id):
    db = SessionLocal()
    try:
        return db.query(models.SMSNotificationJob).filter_by(campaign_id=campaign_id).all()
    finally:
        db.close()


def test_preview_and_summary_say_live_twilio(twilio):
    h = admin()
    summary = client.get("/api/sms/summary", headers=h).json()
    assert summary["is_mock_gateway"] is False and summary["gateway_provider"] == f"Twilio (from {FROM})"
    preview = client.post("/api/sms/preview", headers=h, json={"title": "T", "message": "Hello", "target_audience": "all"}).json()
    assert preview["is_mock_gateway"] is False and "LIVE SMS GATEWAY" in preview["mock_banner"]
    assert not twilio.requests  # preview never sends


def test_broadcast_is_sent_through_twilio_and_failures_are_recorded(twilio):
    h = admin()
    target = _farmer(h)  # seeded, active, SMS enabled
    village = target["village"]
    bad = to_e164(target["phone"])
    twilio.fail_numbers[bad] = (400, 21608, "The number is unverified")

    title = f"Camp {uuid.uuid4().hex[:6]}"
    r = client.post("/api/sms/send", headers=h, json={
        "title": title, "message": "FMD camp Saturday 8 AM", "category": "vaccination_camp",
        "target_audience": "locality", "target_locality": village})
    assert r.status_code == 201, r.text
    assert r.json()["is_mock_delivery"] is False
    campaign_id = r.json()["id"]

    jobs = _jobs_of(campaign_id)
    sent_to = {dict(urllib.parse.parse_qsl(q.content.decode()))["To"] for q in twilio.requests}
    assert len(jobs) == r.json()["recipient_count"] and sent_to == {to_e164(j.phone_number) for j in jobs}
    failed = [j for j in jobs if j.status == "failed"]
    ok = [j for j in jobs if j.status == "submitted"]
    assert failed and all(to_e164(j.phone_number) == bad for j in failed)
    assert all("21608" in j.error_message and j.provider_ref is None for j in failed)
    assert len(ok) + len(failed) == len(jobs)
    assert all(j.provider_ref.startswith("SM") and not j.is_mock for j in ok)

    campaign = next(c for c in client.get("/api/sms/campaigns", headers=h).json() if c["id"] == campaign_id)
    assert campaign["delivery_status"] == f"Sent {len(ok)} of {len(jobs)}, {len(failed)} failed"

    # Retry after the number was verified in Twilio.
    twilio.fail_numbers.clear()
    retried = client.post(f"/api/sms/jobs/{failed[0].id}/retry", headers=h)
    assert retried.status_code == 200 and retried.json()["status"] == "submitted"
    assert retried.json()["provider_ref"].startswith("SM") and retried.json()["retry_count"] == 1


def _sign(params):
    return _twilio_signature(CALLBACK, params, TOKEN)


def test_status_webhook_updates_delivery_and_rejects_forgeries(twilio):
    h = admin()
    farmer = _farmer(h)
    r = client.post("/api/sms/send", headers=h, json={
        "title": f"W {uuid.uuid4().hex[:6]}", "message": "hi", "target_audience": "individual", "target_farmer_id": farmer["id"]})
    (job,) = _jobs_of(r.json()["id"])
    sid = job.provider_ref

    delivered = {"MessageSid": sid, "MessageStatus": "delivered", "AccountSid": SID}
    forged = client.post("/api/sms/twilio/status", data=delivered, headers={"X-Twilio-Signature": "bad"})
    assert forged.status_code == 403
    missing = client.post("/api/sms/twilio/status", data=delivered)
    assert missing.status_code == 403

    ok = client.post("/api/sms/twilio/status", data=delivered, headers={"X-Twilio-Signature": _sign(delivered)})
    assert ok.status_code == 204
    late = {"MessageSid": sid, "MessageStatus": "sent", "AccountSid": SID}
    assert client.post("/api/sms/twilio/status", data=late, headers={"X-Twilio-Signature": _sign(late)}).status_code == 204
    (job,) = _jobs_of(r.json()["id"])
    assert job.status == "delivered"  # the late "sent" report did not move it back

    unknown = {"MessageSid": "SMunknown", "MessageStatus": "delivered"}
    assert client.post("/api/sms/twilio/status", data=unknown, headers={"X-Twilio-Signature": _sign(unknown)}).status_code == 204


def test_status_webhook_reports_failures_with_reason(twilio):
    h = admin()
    farmer = _farmer(h)
    r = client.post("/api/sms/send", headers=h, json={
        "title": f"F {uuid.uuid4().hex[:6]}", "message": "hi", "target_audience": "individual", "target_farmer_id": farmer["id"]})
    (job,) = _jobs_of(r.json()["id"])
    report = {"MessageSid": job.provider_ref, "MessageStatus": "undelivered", "ErrorCode": "30007"}
    assert client.post("/api/sms/twilio/status", data=report, headers={"X-Twilio-Signature": _sign(report)}).status_code == 204
    (job,) = _jobs_of(r.json()["id"])
    assert job.status == "failed" and "30007" in job.error_message


def test_status_webhook_is_off_unless_configured(monkeypatch):
    params = {"MessageSid": "SM1", "MessageStatus": "delivered"}
    assert client.post("/api/sms/twilio/status", data=params).status_code == 404  # simulated gateway
    monkeypatch.setattr(settings, "SMS_PROVIDER", "twilio")
    monkeypatch.setattr(settings, "TWILIO_STATUS_CALLBACK_URL", "")
    assert client.post("/api/sms/twilio/status", data=params).status_code == 404


def test_refresh_status_polls_twilio(twilio):
    h = admin()
    farmer = _farmer(h)
    r = client.post("/api/sms/send", headers=h, json={
        "title": f"R {uuid.uuid4().hex[:6]}", "message": "hi", "target_audience": "individual", "target_farmer_id": farmer["id"]})
    (job,) = _jobs_of(r.json()["id"])
    twilio.message_status[job.provider_ref] = "delivered"
    out = client.post("/api/sms/jobs/refresh-status", headers=h)
    assert out.status_code == 200, out.text
    assert out.json()["updated"] >= 1 and "Twilio" in out.json()["message"]
    (job,) = _jobs_of(r.json()["id"])
    assert job.status == "delivered"


def test_refresh_status_on_simulated_gateway_does_nothing():
    out = client.post("/api/sms/jobs/refresh-status", headers=admin())
    assert out.status_code == 200 and out.json()["checked"] == 0 and "Simulated" in out.json()["message"]


def test_simulated_broadcast_still_records_simulated_delivery():
    h = admin()
    farmer = _farmer(h)
    r = client.post("/api/sms/send", headers=h, json={
        "title": f"S {uuid.uuid4().hex[:6]}", "message": "hi", "target_audience": "individual", "target_farmer_id": farmer["id"]})
    assert r.status_code == 201 and r.json()["is_mock_delivery"] is True
    (job,) = _jobs_of(r.json()["id"])
    assert job.status == "submitted" and job.provider_ref.startswith("SIM-") and job.is_mock


# ---------- command line ----------

def test_sms_test_command(twilio, capsys):
    from app.__main__ import build_parser, cmd_sms_test
    args = build_parser().parse_args(["sms-test", "--to", "9845012345", "--wait", "6"])

    def deliver_soon(_seconds):
        for sid in twilio.message_status:
            twilio.message_status[sid] = "delivered"

    assert cmd_sms_test(args, sleep=deliver_soon) == 0
    out = capsys.readouterr().out
    assert f"Twilio (from {FROM})" in out and "accepted" in out and "Status    : delivered" in out
    assert "9845012345" not in out  # the number is masked

    twilio.fail_numbers["+919845012345"] = (400, 21608, "unverified")
    assert cmd_sms_test(args, sleep=deliver_soon) == 1
    assert "verify this number" in capsys.readouterr().out
