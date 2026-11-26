import os
import re
import uuid
import hashlib
import datetime
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from app.config import settings
from app.database import SessionLocal
from app import models
from app.timeutil import utcnow, local_today

def is_unicode_message(text: str) -> bool:
    try:
        text.encode('ascii')
        return False
    except UnicodeEncodeError:
        return True

def calculate_sms_parts(text: str) -> int:
    length = len(text)
    is_uni = is_unicode_message(text)
    if is_uni:
        # Unicode SMS: 70 chars for single, 67 for concatenated
        return 1 if length <= 70 else (length + 66) // 67
    else:
        # GSM 7-bit: 160 chars for single, 153 for concatenated
        return 1 if length <= 160 else (length + 152) // 153

def validate_phone_number(phone: str) -> bool:
    # Validate Indian mobile number (10 digits, starts with 6, 7, 8, or 9)
    cleaned = re.sub(r'[\s\-\+]', '', phone)
    if cleaned.startswith('91') and len(cleaned) == 12:
        cleaned = cleaned[2:]
    return bool(re.match(r'^[6-9]\d{9}$', cleaned))

def format_indian_phone(phone: str) -> str:
    cleaned = re.sub(r'[\s\-\+]', '', phone)
    if cleaned.startswith('91') and len(cleaned) == 12:
        return f"+91 {cleaned[2:7]} {cleaned[7:]}"
    elif len(cleaned) == 10:
        return f"+91 {cleaned[0:5]} {cleaned[5:]}"
    return phone

def mask_phone_number(phone: str) -> str:
    """Masks phone number for privacy protection in reports and logs."""
    cleaned = re.sub(r'[\s\-\+]', '', phone)
    if cleaned.startswith('91') and len(cleaned) == 12:
        cleaned = cleaned[2:]
    if len(cleaned) == 10:
        return f"+91 {cleaned[:5]} •••••"
    elif len(cleaned) > 4:
        return f"{cleaned[:3]}•••{cleaned[-2:]}"
    return "••••••••••"

def generate_idempotency_key(coop_id: int, source_type: str, source_id: int, farmer_id: int, phone: str) -> str:
    """Generates unique deterministic SHA-256 idempotency key to prevent duplicate SMS."""
    raw = f"{coop_id}:{source_type}:{source_id}:{farmer_id}:{phone}:{local_today().isoformat()}"
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]


# ----------------- Audiences (shared by SMS broadcasts and announcements) -----------------

# Jobs in these states have been (or are being) sent; never send the same message to that farmer again.
ACTIVE_JOB_STATUSES = ("queued", "submitted", "sent", "delivered")


def normalize_village(value: Optional[str]) -> str:
    """'  hosa  Halli ' and 'Hosa Halli' are the same village."""
    return " ".join((value or "").split()).casefold()


def resolve_audience(db: Session, cooperative_id: int, audience: str,
                     locality: Optional[str] = None, farmer_id: Optional[int] = None) -> List["models.Farmer"]:
    """Every ACTIVE farmer of the audience (all | locality / village | individual), whatever their SMS
    preference: these are the in-app recipients. Use sms_recipients() for who also gets an SMS.

    A targeted audience without its target is rejected (422) instead of silently widening to every
    farmer in the cooperative. Village names match ignoring case and extra spaces.
    """
    from fastapi import HTTPException

    query = db.query(models.Farmer).filter(
        models.Farmer.cooperative_id == cooperative_id,
        models.Farmer.is_active == True,
    ).order_by(models.Farmer.id.asc())
    if audience in ("locality", "village"):
        target = normalize_village(locality)
        if not target:
            raise HTTPException(status_code=422, detail="Select a village/locality for a locality broadcast.")
        return [f for f in query.all() if normalize_village(f.village) == target]
    if audience == "individual":
        if not farmer_id:
            raise HTTPException(status_code=422, detail="Select a farmer for an individual message.")
        return query.filter(models.Farmer.id == farmer_id).all()
    if audience == "all":
        return query.all()
    raise HTTPException(status_code=422, detail=f"Unknown audience '{audience}'.")


def sms_recipients(farmers) -> List["models.Farmer"]:
    """Farmers who also get the SMS: SMS switched on, a valid mobile number, and only one message per
    number (two members of a family sharing one phone get one SMS, not two)."""
    from app.account_rules import normalize_mobile

    seen, out = set(), []
    for f in farmers:
        phone = normalize_mobile(f.phone)
        if not f.sms_enabled or not phone or phone in seen:
            continue
        seen.add(phone)
        out.append(f)
    return out


def sms_phone(farmer) -> Optional[str]:
    """The farmer's CURRENT mobile as 10 digits (None when it is not a valid Indian mobile)."""
    from app.account_rules import normalize_mobile
    return normalize_mobile(farmer.phone)


def announcement_is_due(announcement, today: Optional[datetime.date] = None) -> bool:
    """Published, its publish date has arrived and it has not expired: farmers may be told about it."""
    today = today or local_today()
    return bool(
        announcement.is_published
        and announcement.publish_date is not None
        and announcement.publish_date <= today
        and (announcement.expiry_date is None or announcement.expiry_date >= today)
    )


def announcement_audience(db: Session, announcement) -> Optional[List["models.Farmer"]]:
    """Active farmers an announcement is for; None means the whole cooperative (audience 'all').
    Never raises: a bad stored target simply reaches nobody (never everyone)."""
    from fastapi import HTTPException

    audience = announcement.target_audience
    if audience == "all":
        return None
    if audience not in ("village", "individual"):
        return []
    try:
        return resolve_audience(db, announcement.cooperative_id, audience,
                                announcement.target_village, announcement.target_farmer_id)
    except HTTPException:
        return []


# ----------------- SMS Provider Abstraction -----------------

def to_e164(phone: str, default_country_code: str = "91") -> Optional[str]:
    """'98450 12345' / '+91 98450-12345' / '09845012345' -> '+919845012345'; None if it is not a number."""
    raw = (phone or "").strip()
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return None
    if raw.startswith("+"):
        return f"+{digits}" if 8 <= len(digits) <= 15 else None
    if raw.startswith("00"):
        return f"+{digits[2:]}" if 8 <= len(digits) - 2 <= 15 else None
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        return f"+{default_country_code}{digits}"
    if len(digits) == 12 and digits.startswith(default_country_code):
        return f"+{digits}"
    return None


class BaseSMSProvider:
    """Abstract Base Class for SMS Gateway Providers."""
    name = "base"
    is_mock = True

    def send_single(self, to_phone: str, message: str, template_id: Optional[str] = None) -> Dict[str, Any]:
        raise NotImplementedError

    def fetch_status(self, provider_ref: str) -> Dict[str, Any]:
        """Latest delivery state of an already-sent message: {"status": ..., "error_message": ...}."""
        return {"status": None, "error_message": None}

    @property
    def display_name(self) -> str:
        return self.name

    def close(self) -> None:
        pass


class SimulatedSMSProvider(BaseSMSProvider):
    """
    Transparent Development & Testing Provider.
    Does NOT contact cellular network.
    Validates formatting and logs verifiable simulated delivery.
    """
    name = "simulated"
    is_mock = True

    @property
    def display_name(self) -> str:
        return "Simulated Local Development Provider"

    def send_single(self, to_phone: str, message: str, template_id: Optional[str] = None) -> Dict[str, Any]:
        cleaned = re.sub(r'[\s\-\+]', '', to_phone)
        if not validate_phone_number(cleaned):
            return {
                "success": False,
                "status": "failed",
                "provider_ref": None,
                "is_mock": True,
                "error_message": f"Invalid mobile format: {mask_phone_number(to_phone)}"
            }
        sim_id = f"SIM-{uuid.uuid4().hex[:10].upper()}"
        return {
            "success": True,
            "status": "submitted",
            "provider_ref": sim_id,
            "is_mock": True,
            "error_message": None,
            "notes": "Simulated dispatch logged in development mode. No real telecom transmission."
        }

# Twilio message states -> this app's job states (queued/submitted/sent/delivered/failed/cancelled).
TWILIO_STATUS_MAP = {
    "queued": "submitted", "accepted": "submitted", "scheduled": "submitted", "sending": "submitted",
    "sent": "sent", "delivered": "delivered", "read": "delivered",
    "undelivered": "failed", "failed": "failed", "canceled": "cancelled",
}

# Plain-language fixes for the Twilio error codes an admin is most likely to hit.
TWILIO_ERROR_HINTS = {
    20003: "Twilio rejected the credentials - check TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in backend/.env.",
    20404: "Twilio could not find that account or message - check TWILIO_ACCOUNT_SID.",
    21211: "The farmer's mobile number is not a valid phone number.",
    21212: "TWILIO_FROM_NUMBER is not a valid sender - use your Twilio number in +E.164 form.",
    21408: "Sending to this country is turned off - enable India in Twilio Console > Messaging > Settings > Geo permissions.",
    21606: "TWILIO_FROM_NUMBER cannot send SMS to this destination - pick an SMS-capable Twilio number.",
    21608: "Trial accounts can only text verified numbers - verify this number in the Twilio Console or upgrade the account.",
    21610: "The farmer replied STOP to this sender, so Twilio will not message them.",
    21614: "The number is not a mobile number (landline?).",
    21659: "TWILIO_FROM_NUMBER is not a Twilio number on this account.",
    30003: "Phone switched off or unreachable.",
    30004: "Blocked by the recipient or their operator.",
    30005: "Unknown or inactive mobile number.",
    30006: "Landline or operator cannot receive SMS.",
    30007: "Filtered by the mobile operator (in India, unregistered senders are often filtered - see DLT).",
    30008: "Unknown delivery error at the operator.",
}


def describe_twilio_error(code, message: Optional[str] = None) -> str:
    try:
        code = int(code)
    except (TypeError, ValueError):
        code = None
    hint = TWILIO_ERROR_HINTS.get(code) if code else None
    text = f"Twilio error {code}" if code else "Twilio error"
    if message:
        text += f": {message}"
    return f"{text} - {hint}" if hint else text


# Tests inject an httpx.MockTransport here so no request ever leaves the machine.
HTTP_TRANSPORT = None


class TwilioSMSProvider(BaseSMSProvider):
    """Sends SMS through the Twilio Programmable Messaging REST API (no extra SDK needed)."""
    name = "twilio"
    is_mock = False
    API_BASE = "https://api.twilio.com/2010-04-01"

    def __init__(self, account_sid: str, auth_token: str, from_number: str = "", messaging_service_sid: str = "",
                 status_callback_url: str = "", default_country_code: str = "91", transport=None, timeout: float = 15.0):
        import httpx
        self.account_sid = account_sid.strip()
        self.from_number = from_number.strip()
        self.messaging_service_sid = messaging_service_sid.strip()
        self.status_callback_url = status_callback_url.strip()
        self.default_country_code = default_country_code
        self._httpx = httpx
        self._client = httpx.Client(auth=(self.account_sid, auth_token.strip()), timeout=timeout, transport=transport)

    @property
    def display_name(self) -> str:
        sender = f"service {self.messaging_service_sid}" if self.messaging_service_sid else self.from_number
        return f"Twilio (from {sender})"

    def _messages_url(self, sid: str = "") -> str:
        return f"{self.API_BASE}/Accounts/{self.account_sid}/Messages" + (f"/{sid}" if sid else "") + ".json"

    @staticmethod
    def _failure(error_message: str) -> Dict[str, Any]:
        return {"success": False, "status": "failed", "provider_ref": None, "is_mock": False, "error_message": error_message}

    def _error_from(self, response) -> str:
        try:
            body = response.json()
        except ValueError:
            body = {}
        return describe_twilio_error(body.get("code") or response.status_code, body.get("message"))

    def send_single(self, to_phone: str, message: str, template_id: Optional[str] = None) -> Dict[str, Any]:
        to = to_e164(to_phone, self.default_country_code)
        if not to:
            return self._failure(f"Invalid mobile number: {mask_phone_number(to_phone)}")
        form = {"To": to, "Body": message}
        if self.messaging_service_sid:
            form["MessagingServiceSid"] = self.messaging_service_sid
        else:
            form["From"] = self.from_number
        if self.status_callback_url:
            form["StatusCallback"] = self.status_callback_url
        try:
            response = self._client.post(self._messages_url(), data=form)
        except self._httpx.HTTPError as exc:
            return self._failure(f"Could not reach Twilio ({exc.__class__.__name__}) - check the internet connection.")
        if response.status_code >= 400:
            return self._failure(self._error_from(response))
        body = response.json()
        status = TWILIO_STATUS_MAP.get(body.get("status"), "submitted")
        error = describe_twilio_error(body["error_code"], body.get("error_message")) if body.get("error_code") else None
        return {"success": status != "failed", "status": status, "provider_ref": body.get("sid"),
                "is_mock": False, "error_message": error}

    def fetch_status(self, provider_ref: str) -> Dict[str, Any]:
        try:
            response = self._client.get(self._messages_url(provider_ref))
        except self._httpx.HTTPError as exc:
            return {"status": None, "error_message": f"Could not reach Twilio ({exc.__class__.__name__})"}
        if response.status_code >= 400:
            return {"status": None, "error_message": self._error_from(response)}
        body = response.json()
        error = describe_twilio_error(body["error_code"], body.get("error_message")) if body.get("error_code") else None
        return {"status": TWILIO_STATUS_MAP.get(body.get("status")), "error_message": error}

    def close(self) -> None:
        self._client.close()


def get_sms_provider() -> BaseSMSProvider:
    """The gateway chosen by SMS_PROVIDER in backend/.env (validated at startup in config.py)."""
    if settings.SMS_PROVIDER == "twilio":
        return TwilioSMSProvider(
            account_sid=settings.TWILIO_ACCOUNT_SID,
            auth_token=settings.TWILIO_AUTH_TOKEN,
            from_number=settings.TWILIO_FROM_NUMBER,
            messaging_service_sid=settings.TWILIO_MESSAGING_SERVICE_SID,
            status_callback_url=settings.TWILIO_STATUS_CALLBACK_URL,
            default_country_code=settings.SMS_DEFAULT_COUNTRY_CODE,
            transport=HTTP_TRANSPORT,
        )
    return SimulatedSMSProvider()


# Job states only move forward, so a late "sent" callback never overwrites "delivered".
_STATUS_RANK = {"queued": 0, "submitted": 1, "sent": 2, "delivered": 3, "failed": 3, "cancelled": 3}


def apply_delivery_update(job, new_status: Optional[str], error_message: Optional[str] = None) -> bool:
    """Apply a gateway status report to a job. Returns True when something changed."""
    if not new_status or new_status not in _STATUS_RANK:
        return False
    if _STATUS_RANK[new_status] <= _STATUS_RANK.get(job.status, 0) and new_status != job.status:
        return False
    changed = job.status != new_status or (error_message and job.error_message != error_message)
    job.status = new_status
    if error_message:
        job.error_message = error_message
    elif new_status == "delivered":
        job.error_message = None
    if changed:
        job.updated_at = utcnow()
    return bool(changed)


# ----------------- Service Layer & Background Job Processing -----------------

class SMSService:
    @staticmethod
    def preview_campaign(
        title: str,
        message: str,
        recipients: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        valid_recipients = [r for r in recipients if validate_phone_number(r.get("phone", ""))]
        provider = get_sms_provider()
        is_mock = provider.is_mock
        provider.close()
        is_uni = is_unicode_message(message)
        parts = calculate_sms_parts(message)

        mock_banner = (
            "[DEVELOPMENT / SIMULATED SMS MODE] - No SMS gateway is configured (SMS_PROVIDER=simulated). "
            "Messages are recorded in the audit trail but are NOT sent to phones."
            if is_mock else
            f"[LIVE SMS GATEWAY: {provider.display_name}] - Messages will be sent to real phones "
            f"({parts} SMS part(s) each) and charged by the provider."
        )

        sample = []
        for r in valid_recipients[:5]:
            sample.append({
                "name": r.get("name", "Farmer"),
                "phone": mask_phone_number(r.get("phone", "")),
                "village": r.get("village", "")
            })

        return {
            "recipient_count": len(valid_recipients),
            "estimated_parts": parts,
            "sample_recipients": sample,
            "message_length": len(message),
            "is_unicode": is_uni,
            "is_mock_gateway": is_mock,
            "mock_banner": mock_banner
        }

    @staticmethod
    def send_campaign(
        title: str,
        message: str,
        recipients: List[Dict[str, str]],
        admin_username: str
    ) -> Dict[str, Any]:
        valid_recipients = [r for r in recipients if validate_phone_number(r.get("phone", ""))]
        provider = get_sms_provider()
        is_mock = provider.is_mock
        gateway = provider.display_name
        provider.close()

        if not valid_recipients:
            return {
                "success": False,
                "recipient_count": 0,
                "is_mock": is_mock,
                "delivery_status": "No SMS sent: no farmer in this audience has SMS on and a valid mobile (in-app notification only)",
                "message": "No valid 10-digit mobile numbers found among selected target audience."
            }

        # The jobs are sent by dispatch_campaign_jobs() after the response; it updates this status.
        status_text = (
            f"Simulated Delivery Logged ({len(valid_recipients)} recipients)"
            if is_mock else
            f"Sending via gateway ({len(valid_recipients)} recipients)"
        )
        notes = (
            f"Broadcast triggered by admin '{admin_username}' on {utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}. "
            f"Mode: {'Simulated (not sent to phones)' if is_mock else 'Live - ' + gateway}."
        )

        return {
            "success": True,
            "recipient_count": len(valid_recipients),
            "is_mock": is_mock,
            "delivery_status": status_text,
            "notes": notes,
            "message": f"Successfully processed SMS broadcast for {len(valid_recipients)} farmers."
        }


def _send_job(provider: BaseSMSProvider, job) -> None:
    result = provider.send_single(job.phone_number, job.message_text)
    job.status = result.get("status", "submitted")
    job.provider_ref = result.get("provider_ref")
    job.error_message = result.get("error_message")
    job.is_mock = provider.is_mock
    job.sent_at = utcnow()
    job.updated_at = utcnow()


def dispatch_campaign_jobs(campaign_id: int) -> Dict[str, int]:
    """Background worker: send every queued job of a broadcast, then record the outcome on the campaign.

    Runs after the HTTP response (FastAPI BackgroundTasks, in a worker thread), so a large broadcast
    does not keep the admin waiting. Jobs left "queued" by a restart can be sent with Retry.
    """
    db = SessionLocal()
    provider = get_sms_provider()
    accepted = failed = 0
    try:
        campaign = db.get(models.SMSCampaign, campaign_id)
        if not campaign:
            return {"accepted": 0, "failed": 0}
        job_ids = [j.id for j in db.query(models.SMSNotificationJob.id).filter(
            models.SMSNotificationJob.campaign_id == campaign_id,
            models.SMSNotificationJob.status == "queued").all()]
        for job_id in job_ids:
            job = db.get(models.SMSNotificationJob, job_id)
            db.refresh(job)
            if job.status != "queued":  # cancelled by an admin meanwhile
                continue
            _send_job(provider, job)
            if job.status == "failed":
                failed += 1
            else:
                accepted += 1
            db.commit()  # commit per message so progress survives a crash
        total = accepted + failed
        if provider.is_mock:
            campaign.delivery_status = f"Simulated Delivery Logged ({total} recipients)"
        elif failed == 0:
            campaign.delivery_status = f"Sent to gateway ({accepted} of {total})"
        else:
            campaign.delivery_status = f"Sent {accepted} of {total}, {failed} failed"
        db.commit()
        return {"accepted": accepted, "failed": failed}
    finally:
        provider.close()
        db.close()


def refresh_job_statuses(db: Session, cooperative_id: int, days: int = 7, limit: int = 200) -> Dict[str, Any]:
    """Ask the gateway for the latest state of recently sent messages (no public webhook needed)."""
    provider = get_sms_provider()
    try:
        if provider.is_mock:
            return {"checked": 0, "updated": 0, "errors": 0,
                    "message": "Simulated gateway: messages are not sent, so there is nothing to refresh."}
        since = utcnow() - datetime.timedelta(days=days)
        jobs = db.query(models.SMSNotificationJob).filter(
            models.SMSNotificationJob.cooperative_id == cooperative_id,
            models.SMSNotificationJob.is_mock == False,
            models.SMSNotificationJob.provider_ref.isnot(None),
            models.SMSNotificationJob.status.in_(["submitted", "sent"]),
            models.SMSNotificationJob.created_at >= since,
        ).order_by(models.SMSNotificationJob.created_at.desc()).limit(limit).all()
        updated = errors = 0
        for job in jobs:
            report = provider.fetch_status(job.provider_ref)
            if report["status"] is None:
                errors += 1
                continue
            if apply_delivery_update(job, report["status"], report.get("error_message")):
                updated += 1
        db.commit()
        message = f"Checked {len(jobs)} message(s) with {provider.display_name}: {updated} updated"
        if errors:
            message += f", {errors} could not be checked"
        return {"checked": len(jobs), "updated": updated, "errors": errors, "message": message + "."}
    finally:
        provider.close()


# ----------------- Asynchronous Background Task Handlers -----------------

def queue_announcement_sms_jobs(announcement_id: int, cooperative_id: int):
    """
    Asynchronous background worker that resolves recipients for an announcement,
    deduplicates using idempotency keys, and dispatches jobs.
    """
    db = SessionLocal()
    provider = None
    try:
        announcement = db.query(models.Announcement).filter(
            models.Announcement.id == announcement_id,
            models.Announcement.cooperative_id == cooperative_id
        ).first()
        # Drafts, future-dated, expired or since-unpublished announcements are never texted.
        if not announcement or not announcement.sms_notify or not announcement_is_due(announcement):
            return

        coop = db.query(models.Cooperative).filter(models.Cooperative.id == cooperative_id).first()
        coop_name = coop.name if coop else "Dairy Cooperative"

        # Same audience as the in-app notification (village matched ignoring case/spaces), then only
        # opted-in farmers with a valid number, one SMS per phone number.
        farmers = announcement_audience(db, announcement)
        if farmers is None:
            farmers = resolve_audience(db, cooperative_id, "all")
        recipients = sms_recipients(farmers)

        # Farmers / numbers already texted about this announcement (re-publishing must not re-send).
        earlier = db.query(models.SMSNotificationJob).filter(
            models.SMSNotificationJob.cooperative_id == cooperative_id,
            models.SMSNotificationJob.source_type == "announcement",
            models.SMSNotificationJob.source_id == announcement.id,
            models.SMSNotificationJob.status.in_(ACTIVE_JOB_STATUSES),
        ).all()
        done_farmers = {j.farmer_id for j in earlier}
        from app.account_rules import normalize_mobile
        done_phones = {normalize_mobile(j.phone_number) for j in earlier}

        provider = get_sms_provider()
        is_mock = provider.is_mock

        # Standard approved template formatting:
        # "DairySathi: New update from {coop} - {title}. {content} Contact: {contact}"
        contact_str = f" Contact: {announcement.contact_info}" if announcement.contact_info else ""
        link_str = f" Info: {announcement.official_link}" if announcement.official_link else ""
        body = announcement.content[:100] + ("..." if len(announcement.content) > 100 else "")
        sms_text = f"DairySathi: {coop_name} Notice - {announcement.title}. {body}{link_str}{contact_str}"

        for f in recipients:
            phone = sms_phone(f)
            if f.id in done_farmers or phone in done_phones:
                continue

            idempotency_key = generate_idempotency_key(cooperative_id, "announcement", announcement.id, f.id, phone)
            existing_job = db.query(models.SMSNotificationJob).filter_by(idempotency_key=idempotency_key).first()
            if existing_job and existing_job.status in ACTIVE_JOB_STATUSES:
                continue # Deduplicated: avoid duplicate SMS

            job = existing_job or models.SMSNotificationJob(
                cooperative_id=cooperative_id,
                source_type="announcement",
                source_id=announcement.id,
                farmer_id=f.id,
                recipient_name=f.full_name,
                phone_number=phone,
                message_text=sms_text,
                idempotency_key=idempotency_key,
                is_mock=is_mock
            )
            if existing_job:  # failed / cancelled earlier today: send the current text again
                job.message_text = sms_text
                job.status = "queued"
            else:
                db.add(job)
            db.flush()

            _send_job(provider, job)
            db.commit()  # per message, so a crash part-way never re-sends the ones already sent
            done_phones.add(phone)
    finally:
        if provider is not None:
            provider.close()
        db.close()


def queue_vaccination_sms_job(reminder_id: int, cooperative_id: int) -> Optional[int]:
    """Send the vaccination / care reminder SMS for one reminder now.

    Returns the id of the job that was sent (or of the one already sent today for this reminder),
    or None when nothing may be sent: reminder missing / completed / cancelled, farmer inactive,
    SMS off or no valid number. The API checks those first and explains them to the admin.
    """
    db = SessionLocal()
    try:
        reminder = db.query(models.CattleReminder).filter(
            models.CattleReminder.id == reminder_id,
            models.CattleReminder.cooperative_id == cooperative_id
        ).first()
        if not reminder or reminder.status in ("completed", "cancelled") or reminder.administered_date:
            return None

        farmer = reminder.farmer
        if not farmer or not farmer.is_active or not farmer.sms_enabled:
            return None
        phone = sms_phone(farmer)
        if not phone:
            return None

        coop = reminder.cooperative
        coop_name = coop.name if coop else "Dairy Cooperative"
        vet_contact = (coop.vet_contact_phone or coop.contact_phone) if coop else "080-12345678"
        cow = reminder.cattle
        mine = cow is not None and cow.farmer_id == reminder.farmer_id and cow.cooperative_id == reminder.cooperative_id
        animal_tag = cow.tag_number if mine else "Herd Cattle"
        when = "was due on" if reminder.due_date < local_today() else "is due on"

        # Standard approved template formatting:
        # "DairySathi: Vaccination reminder for animal {animal_tag}: {vaccination_name} is due on {due_date}. Contact {coop} for verified guidance."
        sms_text = (
            f"DairySathi: Vaccination reminder for {animal_tag}: {reminder.title} {when} {reminder.due_date}. "
            f"Contact {coop_name} ({vet_contact}) for verified guidance."
        )

        idempotency_key = generate_idempotency_key(cooperative_id, "vaccination", reminder.id, farmer.id, phone)
        existing_job = db.query(models.SMSNotificationJob).filter_by(idempotency_key=idempotency_key).first()
        if existing_job and existing_job.status in ACTIVE_JOB_STATUSES:
            return existing_job.id  # Deduplicated: already sent today

        provider = get_sms_provider()
        is_mock = provider.is_mock

        job = existing_job or models.SMSNotificationJob(
            cooperative_id=cooperative_id,
            source_type="vaccination",
            source_id=reminder.id,
            farmer_id=farmer.id,
            recipient_name=farmer.full_name,
            phone_number=phone,
            message_text=sms_text,
            idempotency_key=idempotency_key,
            is_mock=is_mock
        )
        if existing_job:
            job.message_text = sms_text
            job.status = "queued"
        else:
            db.add(job)
        db.flush()

        try:
            _send_job(provider, job)
        finally:
            provider.close()
        db.commit()
        return job.id
    finally:
        db.close()
