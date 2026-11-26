import datetime
from zoneinfo import ZoneInfo

from app.config import settings


def utcnow() -> datetime.datetime:
    """Naive UTC timestamp (matches existing DateTime columns) without the deprecated utcnow()."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _zone():
    name = (settings.APP_TIMEZONE or "").strip()
    return None if not name or name.lower() == "local" else ZoneInfo(name)


def local_now() -> datetime.datetime:
    """Wall-clock time at the cooperative (APP_TIMEZONE, default Asia/Kolkata), as a naive datetime.

    Servers and Docker containers usually run on UTC; without this, "today" would still be
    yesterday in India until 05:30 and morning milk would be refused as "in the future".
    """
    zone = _zone()
    return datetime.datetime.now(zone).replace(tzinfo=None) if zone else datetime.datetime.now()


def local_today() -> datetime.date:
    """The cooperative's current date (use instead of datetime.date.today())."""
    return local_now().date()
