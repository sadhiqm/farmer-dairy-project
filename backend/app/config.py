import os
import secrets
import warnings
from typing import List
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(os.path.join(_BACKEND_DIR, ".env"), ".env"),
        extra="ignore",
        # `COOKIE_SECURE=` (or any setting left empty in .env) means "not set": use the default
        # instead of failing to parse an empty string.
        env_ignore_empty=True,
    )

    PROJECT_NAME: str = "DairySathi API"
    PROJECT_VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api"
    ENVIRONMENT: str = "development"  # set to "production" to enforce strict checks
    # The cooperative's time zone: decides what "today" is for milk entry, bills and reports, even
    # when the server runs on UTC. "local" = the server's own clock.
    APP_TIMEZONE: str = "Asia/Kolkata"

    # Database (no credentials baked in; set DATABASE_URL in .env)
    DATABASE_URL: str = "sqlite:///./dairysathi.db"

    # Security
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8  # 8 hours

    # Comma-separated list of allowed browser origins
    CORS_ORIGINS: str = "http://localhost:5174,http://127.0.0.1:5174,http://localhost:5173"

    # Session cookie (httpOnly) used by the web app. Bearer tokens still work for API clients.
    COOKIE_NAME: str = "dairysathi_session"
    COOKIE_SECURE: bool | None = None      # default: True only when ENVIRONMENT=production
    COOKIE_SAMESITE: str = "lax"           # use "none" (requires Secure) if API and web are on different sites
    CSRF_HEADER_VALUE: str = "dairysathi-web"

    # Login throttling
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # External integrations (optional)
    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""

    # SMS gateway. "simulated" (default) records messages but sends nothing; "twilio" sends real SMS.
    SMS_PROVIDER: str = "simulated"
    SMS_DEFAULT_COUNTRY_CODE: str = "91"     # added to 10-digit numbers stored without a country code
    TWILIO_ACCOUNT_SID: str = ""             # AC... (Twilio Console > Account info)
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_FROM_NUMBER: str = ""             # your Twilio number in +E.164 form, e.g. +15005550006
    TWILIO_MESSAGING_SERVICE_SID: str = ""   # optional MG...; used instead of TWILIO_FROM_NUMBER when set
    # Optional public https URL of /api/sms/twilio/status so Twilio can report delivered/failed.
    # Leave empty on a LAN (Twilio cannot reach it); use the "Refresh" button on the SMS page instead.
    TWILIO_STATUS_CALLBACK_URL: str = ""

    # Optional regex of extra allowed origins. In development it defaults to localhost plus
    # private-network addresses (10.x, 192.168.x, 172.16-31.x) so the app works when opened via a
    # LAN IP; in production there is no default, so only CORS_ORIGINS is allowed.
    CORS_ORIGIN_REGEX: str | None = None

    # Optional regex of extra allowed origins. In development it defaults to localhost plus
    # private-network addresses (10.x, 192.168.x, 172.16-31.x) so the app works when opened via a
    # LAN IP; in production there is no default, so only CORS_ORIGINS is allowed.
    CORS_ORIGIN_REGEX: str | None = None

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def cors_origin_regex(self) -> str | None:
        if self.CORS_ORIGIN_REGEX:
            return self.CORS_ORIGIN_REGEX
        if self.ENVIRONMENT.lower() == "production":
            return None
        return (
            r"^https?://(localhost|127\.0\.0\.1|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
            r"|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(:\d+)?$"
        )

    @property
    def cookie_secure(self) -> bool:
        if self.COOKIE_SECURE is not None:
            return self.COOKIE_SECURE
        return self.ENVIRONMENT.lower() == "production"

    @model_validator(mode="after")
    def _check_timezone(self):
        name = (self.APP_TIMEZONE or "").strip()
        if name and name.lower() != "local":
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            try:
                ZoneInfo(name)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError(f"APP_TIMEZONE '{name}' is not a known time zone (example: Asia/Kolkata).")
        return self

    @model_validator(mode="after")
    def _check_sms(self):
        """Fail at startup rather than silently simulating when a live gateway was asked for."""
        self.SMS_PROVIDER = (self.SMS_PROVIDER or "simulated").strip().lower()
        if self.SMS_PROVIDER not in ("simulated", "twilio"):
            raise ValueError(f"SMS_PROVIDER must be 'simulated' or 'twilio', not '{self.SMS_PROVIDER}'.")
        if self.SMS_PROVIDER == "twilio":
            missing = [name for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN") if not getattr(self, name).strip()]
            if not (self.TWILIO_FROM_NUMBER.strip() or self.TWILIO_MESSAGING_SERVICE_SID.strip()):
                missing.append("TWILIO_FROM_NUMBER (or TWILIO_MESSAGING_SERVICE_SID)")
            if missing:
                raise ValueError("SMS_PROVIDER=twilio needs these settings in backend/.env: " + ", ".join(missing))
            if not self.TWILIO_ACCOUNT_SID.strip().startswith("AC"):
                raise ValueError("TWILIO_ACCOUNT_SID should start with 'AC' (copy it from the Twilio Console).")
        return self

    @model_validator(mode="after")
    def _check_secret(self):
        weak = (not self.SECRET_KEY) or self.SECRET_KEY.startswith("change-this") or len(self.SECRET_KEY) < 32
        if weak:
            if self.ENVIRONMENT.lower() == "production":
                raise ValueError("SECRET_KEY must be set to a random string of 32+ characters in production.")
            warnings.warn(
                "SECRET_KEY is missing/weak; using a random per-process key. "
                "Tokens will be invalidated on restart. Set SECRET_KEY in backend/.env."
            )
            self.SECRET_KEY = secrets.token_urlsafe(48)
        return self


settings = Settings()
