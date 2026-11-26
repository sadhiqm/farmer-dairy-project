import os

# Tests must never send real SMS, even when backend/.env has live Twilio credentials: the seeded
# farmer numbers look like real Indian mobiles. Environment variables override .env, so force the
# simulated gateway before the app (and its settings) is imported.
os.environ["SMS_PROVIDER"] = "simulated"
# Tests compute dates with the machine's clock (datetime.date.today()), so the server must use the
# same clock; the cooperative-timezone logic itself is covered in test_timezone.py.
os.environ["APP_TIMEZONE"] = "local"

import httpx  # noqa: E402
import pytest  # noqa: E402


def _no_real_sms(request):
    raise AssertionError(f"a test tried to call a real SMS gateway: {request.method} {request.url}")


@pytest.fixture(autouse=True)
def _block_real_sms_gateway(monkeypatch):
    """Tests that exercise Twilio install their own fake transport; anything else fails loudly."""
    from app import sms_service
    monkeypatch.setattr(sms_service, "HTTP_TRANSPORT", httpx.MockTransport(_no_real_sms))
    yield


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    from app import security
    security._failed_logins.clear()
    yield
    security._failed_logins.clear()
