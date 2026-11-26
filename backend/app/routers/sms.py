import base64
import hashlib
import hmac
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status, BackgroundTasks
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app import models, schemas
from app.security import get_current_admin
from app.timeutil import utcnow
from app.sms_service import (
    SMSService,
    TWILIO_STATUS_MAP,
    announcement_is_due,
    apply_delivery_update,
    describe_twilio_error,
    dispatch_campaign_jobs,
    mask_phone_number,
    refresh_job_statuses,
    resolve_audience,
    sms_phone,
    sms_recipients,
    get_sms_provider,
    generate_idempotency_key,
    queue_vaccination_sms_job
)

router = APIRouter(prefix="/sms", tags=["SMS Notifications"])

# In-app notification wording per SMS category: (English title prefix, Kannada title prefix, notification category)
CATEGORY_NOTIFICATION = {
    "scheme": ("Government Scheme", "ಸರ್ಕಾರಿ ಯೋಜನೆ", "announcement"),
    "vaccination_camp": ("Vaccination Camp Alert", "ಲಸಿಕಾ ಶಿಬಿರ ಸೂಚನೆ", "cattle"),
    "cooperative_notice": ("Cooperative Announcement", "ಸಹಕಾರ ಸಂಘದ ಪ್ರಕಟಣೆ", "announcement"),
    "payment": ("Payment Update", "ಪಾವತಿ ಮಾಹಿತಿ", "payment"),
    "advisory": ("Dairy Advisory", "ಹೈನು ಸಲಹೆ", "announcement"),
}


def _audience_query(db: Session, cooperative_id: int, audience: str, locality: Optional[str], farmer_id: Optional[int]):
    """Every ACTIVE farmer of the chosen audience: all of them get the in-app notification.
    Who also gets the SMS (SMS on, valid number, one per phone) is sms_recipients(...) of this list.

    A targeted audience without its target is rejected (422) instead of silently widening to every
    farmer in the cooperative; villages match ignoring case and extra spaces.
    """
    return resolve_audience(db, cooperative_id, audience, locality, farmer_id)


def _sms_recipient_rows(farmers) -> List[dict]:
    return [{"name": f.full_name, "phone": sms_phone(f), "village": f.village} for f in sms_recipients(farmers)]


@router.get("/campaigns", response_model=List[schemas.SMSCampaignResponse])
def get_campaign_history(
    category: Optional[str] = None,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Returns SMS campaign history for the authenticated admin's cooperative (optionally one category)."""
    query = db.query(models.SMSCampaign).filter(
        models.SMSCampaign.cooperative_id == admin.cooperative_id
    )
    if category:
        query = query.filter(models.SMSCampaign.category == category)
    return query.order_by(models.SMSCampaign.sent_at.desc()).all()


@router.get("/jobs", response_model=List[schemas.SMSJobResponse])
def get_notification_jobs(
    source_type: Optional[str] = None,
    job_status: Optional[str] = None,
    limit: int = 100,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Returns individual notification delivery jobs for the authenticated cooperative.
    Phone numbers are masked to protect personal privacy.
    """
    query = db.query(models.SMSNotificationJob).filter(
        models.SMSNotificationJob.cooperative_id == admin.cooperative_id
    )

    if source_type:
        query = query.filter(models.SMSNotificationJob.source_type == source_type)
    if job_status:
        query = query.filter(models.SMSNotificationJob.status == job_status)

    jobs = query.order_by(models.SMSNotificationJob.created_at.desc()).limit(limit).all()

    results = []
    for j in jobs:
        resp = schemas.SMSJobResponse.model_validate(j)
        resp.phone_number = mask_phone_number(j.phone_number)
        results.append(resp)

    return results


@router.get("/summary", response_model=schemas.SMSDeliverySummaryResponse)
def get_delivery_summary(
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Returns aggregate delivery counts and gateway provider status."""
    jobs = db.query(models.SMSNotificationJob).filter(
        models.SMSNotificationJob.cooperative_id == admin.cooperative_id
    ).all()

    total = len(jobs)
    queued = sum(1 for j in jobs if j.status == "queued")
    submitted = sum(1 for j in jobs if j.status == "submitted")
    sent = sum(1 for j in jobs if j.status == "sent")
    delivered = sum(1 for j in jobs if j.status == "delivered")
    failed = sum(1 for j in jobs if j.status == "failed")
    cancelled = sum(1 for j in jobs if j.status == "cancelled")

    provider = get_sms_provider()
    is_mock = provider.is_mock
    provider_name = provider.display_name
    provider.close()

    return schemas.SMSDeliverySummaryResponse(
        total_jobs=total,
        queued=queued,
        submitted=submitted,
        sent=sent,
        delivered=delivered,
        failed=failed,
        cancelled=cancelled,
        is_mock_gateway=is_mock,
        gateway_provider=provider_name
    )


@router.post("/preview", response_model=schemas.SMSPreviewResponse)
def preview_campaign(
    req: schemas.SMSPreviewRequest,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Validates mobile recipients, estimates SMS parts/character encoding,
    and returns a preview with sample recipients and mock/live gateway status.
    """
    farmers = _audience_query(
        db, admin.cooperative_id, req.target_audience, req.target_locality, req.target_farmer_id
    )
    preview_result = SMSService.preview_campaign(
        title=req.title,
        message=req.message,
        recipients=_sms_recipient_rows(farmers)
    )
    preview_result["in_app_recipient_count"] = len(farmers)
    return preview_result


@router.post("/send", response_model=schemas.SMSCampaignResponse, status_code=status.HTTP_201_CREATED)
def send_campaign(
    data: schemas.SMSCampaignCreate,
    background_tasks: BackgroundTasks,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Dispatches SMS announcement to target farmer audience.
    Saves campaign, queues one delivery job per farmer (sent by the configured gateway right after
    this response), and creates in-app notifications.
    """
    if not data.message.strip():
        raise HTTPException(status_code=400, detail="SMS message cannot be empty.")

    farmers = _audience_query(
        db, admin.cooperative_id, data.target_audience, data.target_locality, data.target_farmer_id
    )
    if not farmers:
        raise HTTPException(status_code=400, detail="No active farmers found matching selected audience.")

    texted = sms_recipients(farmers)  # SMS on, valid number, one per phone
    recipients = _sms_recipient_rows(farmers)

    dispatch_res = SMSService.send_campaign(
        title=data.title,
        message=data.message,
        recipients=recipients,
        admin_username=admin.username
    )

    campaign = models.SMSCampaign(
        cooperative_id=admin.cooperative_id,
        admin_id=admin.id,
        title=data.title.strip(),
        message=data.message.strip(),
        category=data.category,
        target_audience=data.target_audience,
        target_locality=data.target_locality,
        target_farmer_id=data.target_farmer_id,
        recipient_count=dispatch_res["recipient_count"],
        is_mock_delivery=dispatch_res["is_mock"],
        delivery_status=dispatch_res["delivery_status"],
        notes=dispatch_res.get("notes")
    )
    db.add(campaign)
    db.flush()

    # One queued job per SMS recipient; dispatch_campaign_jobs sends them after the response.
    for f in texted:
        phone = sms_phone(f)
        idempotency_key = generate_idempotency_key(admin.cooperative_id, "campaign", campaign.id, f.id, phone)
        job = models.SMSNotificationJob(
            cooperative_id=admin.cooperative_id,
            campaign_id=campaign.id,
            source_type="campaign",
            source_id=campaign.id,
            farmer_id=f.id,
            recipient_name=f.full_name,
            phone_number=phone,
            message_text=data.message.strip(),
            status="queued",
            is_mock=dispatch_res["is_mock"],
            idempotency_key=idempotency_key,
        )
        db.add(job)

    # In-app notification for EVERY active farmer of the audience, also those with SMS off or no
    # valid number (the in-app copy is how they hear about it).
    prefix_en, prefix_kn, notif_category = CATEGORY_NOTIFICATION[data.category]
    for f in farmers:
        notif = models.Notification(
            cooperative_id=admin.cooperative_id,
            farmer_id=f.id,
            title=f"{prefix_en}: {data.title}",
            title_kn=f"{prefix_kn}: {data.title}",
            message=data.message,
            message_kn=data.message,
            category=notif_category
        )
        db.add(notif)

    db.commit()
    db.refresh(campaign)
    if texted:
        background_tasks.add_task(dispatch_campaign_jobs, campaign.id)
    return campaign


@router.post("/jobs/refresh-status")
def refresh_delivery_status(
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Asks the live gateway for the latest delivered/failed state of recent messages.

    Works on a LAN without a public URL (unlike the Twilio status webhook).
    """
    return refresh_job_statuses(db, admin.cooperative_id)


def _twilio_signature(url: str, params: dict, auth_token: str) -> str:
    """Twilio's request signature: HMAC-SHA1 of the URL followed by the sorted POST parameters."""
    payload = url + "".join(f"{key}{params[key]}" for key in sorted(params))
    digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


@router.post("/twilio/status", status_code=status.HTTP_204_NO_CONTENT, include_in_schema=False)
async def twilio_status_callback(request: Request, db: Session = Depends(get_db)):
    """Delivery reports from Twilio (StatusCallback). Public, but only accepts requests signed with
    TWILIO_AUTH_TOKEN for the exact TWILIO_STATUS_CALLBACK_URL."""
    callback_url = settings.TWILIO_STATUS_CALLBACK_URL.strip()
    if settings.SMS_PROVIDER != "twilio" or not callback_url:
        raise HTTPException(status_code=404, detail="Not Found")
    params = {key: value for key, value in (await request.form()).items()}
    expected = _twilio_signature(callback_url, params, settings.TWILIO_AUTH_TOKEN.strip())
    if not hmac.compare_digest(expected, request.headers.get("X-Twilio-Signature", "")):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")

    sid = params.get("MessageSid") or params.get("SmsSid")
    job = db.query(models.SMSNotificationJob).filter(models.SMSNotificationJob.provider_ref == sid).first() if sid else None
    if job:
        state = params.get("MessageStatus") or params.get("SmsStatus")
        error = describe_twilio_error(params["ErrorCode"]) if params.get("ErrorCode") else None
        if apply_delivery_update(job, TWILIO_STATUS_MAP.get(state), error):
            db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/jobs/{job_id}/retry", response_model=schemas.SMSJobResponse)
def retry_sms_job(
    job_id: int,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Retries one FAILED message (never a queued one, which may be being sent right now), up to the
    job's max_retries. The farmer is checked again first (still active, SMS still on) and the
    message goes to their CURRENT mobile number.
    """
    job = db.query(models.SMSNotificationJob).filter(
        models.SMSNotificationJob.id == job_id,
        models.SMSNotificationJob.cooperative_id == admin.cooperative_id
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="Notification job not found.")

    if job.status != "failed":
        raise HTTPException(status_code=409, detail=(
            f"Only failed messages can be retried; this one is '{job.status}'."))
    retries, limit = job.retry_count or 0, job.max_retries if job.max_retries is not None else 3
    if retries >= limit:
        raise HTTPException(status_code=409, detail=(
            f"This message has already been retried {retries} time(s), the limit. Check the number with the farmer."))

    farmer = db.get(models.Farmer, job.farmer_id) if job.farmer_id else None
    if not farmer or farmer.cooperative_id != admin.cooperative_id:
        raise HTTPException(status_code=400, detail="The farmer of this message no longer exists; it was not resent.")
    if not farmer.is_active:
        raise HTTPException(status_code=400, detail=f"{farmer.full_name} is deactivated; the message was not resent.")
    if not farmer.sms_enabled:
        raise HTTPException(status_code=400, detail=f"{farmer.full_name} has turned SMS off; the message was not resent.")
    phone = sms_phone(farmer)
    if not phone:
        raise HTTPException(status_code=400, detail=(
            f"{farmer.full_name}'s mobile number '{mask_phone_number(farmer.phone)}' is not valid; update it first."))

    # The thing the message is about must still be current.
    if job.source_type == "announcement":
        announcement = db.query(models.Announcement).filter(
            models.Announcement.id == job.source_id,
            models.Announcement.cooperative_id == admin.cooperative_id).first()
        if not announcement or not announcement_is_due(announcement):
            raise HTTPException(status_code=400, detail=(
                "The announcement was deleted, unpublished or has expired; the message was not resent."))
    elif job.source_type == "vaccination":
        reminder = db.query(models.CattleReminder).filter(
            models.CattleReminder.id == job.source_id,
            models.CattleReminder.cooperative_id == admin.cooperative_id).first()
        if not reminder or reminder.status in ("completed", "cancelled") or reminder.administered_date:
            raise HTTPException(status_code=400, detail=(
                "The reminder was deleted, completed or cancelled; the message was not resent."))

    # Claim the job atomically so two clicks (or two admins) cannot send it twice.
    claimed = db.query(models.SMSNotificationJob).filter(
        models.SMSNotificationJob.id == job.id,
        models.SMSNotificationJob.status == "failed",
    ).update({"status": "queued", "updated_at": utcnow()}, synchronize_session=False)
    db.commit()
    if not claimed:
        raise HTTPException(status_code=409, detail="This message is already being retried.")
    db.refresh(job)

    job.phone_number = phone
    job.recipient_name = farmer.full_name
    provider = get_sms_provider()
    try:
        res = provider.send_single(phone, job.message_text)
    finally:
        provider.close()

    job.retry_count = retries + 1
    job.status = res.get("status", "submitted")
    job.provider_ref = res.get("provider_ref")
    job.error_message = res.get("error_message")
    job.is_mock = provider.is_mock
    job.sent_at = utcnow()
    job.updated_at = utcnow()

    db.commit()
    db.refresh(job)

    resp = schemas.SMSJobResponse.model_validate(job)
    resp.phone_number = mask_phone_number(job.phone_number)
    return resp


@router.post("/jobs/{job_id}/cancel", response_model=schemas.SMSJobResponse)
def cancel_sms_job(
    job_id: int,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Cancels a message that is still waiting in the queue (anything already handed to the gateway
    cannot be called back, and failed messages simply stay failed)."""
    job = db.query(models.SMSNotificationJob).filter(
        models.SMSNotificationJob.id == job_id,
        models.SMSNotificationJob.cooperative_id == admin.cooperative_id
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="Notification job not found.")

    # Conditional update: if the background sender picked it up meanwhile, nothing changes.
    cancelled = db.query(models.SMSNotificationJob).filter(
        models.SMSNotificationJob.id == job.id,
        models.SMSNotificationJob.status == "queued",
    ).update({"status": "cancelled", "updated_at": utcnow()}, synchronize_session=False)
    db.commit()
    if not cancelled:
        db.refresh(job)
        raise HTTPException(status_code=409, detail=(
            f"Only messages still waiting in the queue can be cancelled; this one is '{job.status}'."))
    db.refresh(job)

    resp = schemas.SMSJobResponse.model_validate(job)
    resp.phone_number = mask_phone_number(job.phone_number)
    return resp


@router.post("/reminders/{reminder_id}/send", response_model=schemas.SMSJobResponse)
def dispatch_vaccination_sms(
    reminder_id: int,
    background_tasks: BackgroundTasks,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Sends the SMS reminder for one open vaccination / care reminder to its farmer, and returns the
    job that was sent (or the one already sent today for this reminder).
    """
    reminder = db.query(models.CattleReminder).filter(
        models.CattleReminder.id == reminder_id,
        models.CattleReminder.cooperative_id == admin.cooperative_id
    ).first()
    if not reminder:
        raise HTTPException(status_code=404, detail="Vaccination reminder not found.")

    if reminder.status == "cancelled":
        raise HTTPException(status_code=400, detail="This reminder was cancelled; no SMS was sent.")
    if reminder.status == "completed" or reminder.administered_date:
        raise HTTPException(status_code=400, detail="This reminder is already completed; no SMS was sent.")

    farmer = reminder.farmer
    if not farmer:
        raise HTTPException(status_code=400, detail="The farmer of this reminder no longer exists.")
    if not farmer.is_active:
        raise HTTPException(status_code=400, detail=f"{farmer.full_name} is deactivated; no SMS was sent.")
    if not farmer.sms_enabled:
        raise HTTPException(status_code=400, detail=f"{farmer.full_name} has opted out of SMS notifications.")
    if not sms_phone(farmer):
        raise HTTPException(status_code=400, detail=f"Farmer phone number '{mask_phone_number(farmer.phone)}' is invalid.")

    job_id = queue_vaccination_sms_job(reminder.id, admin.cooperative_id)
    job = db.get(models.SMSNotificationJob, job_id) if job_id else None
    if not job:
        raise HTTPException(status_code=409, detail="The SMS could not be created; reload the reminder and try again.")

    resp = schemas.SMSJobResponse.model_validate(job)
    resp.phone_number = mask_phone_number(job.phone_number)
    return resp
