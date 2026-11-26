"""'Today' follows the cooperative's time zone, not the server's (UTC) clock."""
import datetime
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from pydantic import ValidationError

from app import timeutil
from app.config import Settings, settings


class _FrozenDateTime(datetime.datetime):
    """datetime whose now() is 2026-11-20 23:10 UTC (= 2026-11-21 04:40 in India)."""
    @classmethod
    def now(cls, tz=None):
        instant = datetime.datetime(2026, 11, 20, 23, 10, tzinfo=datetime.timezone.utc)
        return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)


def test_local_today_uses_the_cooperative_time_zone(monkeypatch):
    monkeypatch.setattr(timeutil.datetime, "datetime", _FrozenDateTime)
    monkeypatch.setattr(settings, "APP_TIMEZONE", "Asia/Kolkata")
    assert timeutil.local_today() == datetime.date(2026, 11, 21)       # already the 21st in India
    assert timeutil.local_now().hour == 4 and timeutil.local_now().minute == 40
    monkeypatch.setattr(settings, "APP_TIMEZONE", "UTC")
    assert timeutil.local_today() == datetime.date(2026, 11, 20)


def test_unknown_time_zone_is_rejected_at_startup(monkeypatch):
    monkeypatch.delenv("APP_TIMEZONE", raising=False)  # conftest sets "local" for the other tests
    with pytest.raises(ValidationError, match="APP_TIMEZONE"):
        Settings(_env_file=None, APP_TIMEZONE="Mars/Olympus")
    assert Settings(_env_file=None).APP_TIMEZONE == "Asia/Kolkata"
    assert Settings(_env_file=None, APP_TIMEZONE="local").APP_TIMEZONE == "local"
