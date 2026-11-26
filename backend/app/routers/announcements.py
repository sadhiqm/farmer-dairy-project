import datetime
from typing import List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from app.database import get_db
from app import models, schemas
from app.security import get_current_admin, get_current_user_payload
from app.timeutil import utcnow, local_today
from app.sms_service import (
    announcement_audience,
    announcement_is_due,
    normalize_village,
    queue_announcement_sms_jobs,
)

router = APIRouter(prefix="/announcements", tags=["Cooperative Schemes & Announcements"])

# Optional text columns: "" from a form means "no value".
_NULLABLE_TEXT = ("title_kn", "content_kn", "target_village", "official_link", "contact_info")


# =====================================================================
# Delivery: in-app notifications (+ SMS) only for published, due announcements
# =====================================================================
def _notification_text(a: models.Announcement) -> dict:
    content_kn = a.content_kn or ""
    return {
        "title": f"Scheme / Notice: {a.title}"[:200],
        "title_kn": f"ಯೋಜನೆ / ಸೂಚನೆ: {a.title_kn or a.title}"[:250],
        "message": a.content[:200] + ("..." if len(a.content) > 200 else ""),
        "message_kn": (content_kn[:200] + ("..." if len(content_kn) > 200 else "")) if content_kn else None,
    }


def _linked_notifications(db: Session, announcement_id: int) -> List[models.Notification]:
    return db.query(models.Notification).join(
        models.AnnouncementNotification,
        models.AnnouncementNotification.notification_id == models.Notification.id,
    ).filter(models.AnnouncementNotification.announcement_id == announcement_id).all()


def deliver_announcement(db: Session, a: models.Announcement, today: Optional[datetime.date] = None) -> int:
    """Create the in-app notifications of a published announcement whose publish date has arrived.

    Audience "all" gets one shared (broadcast) notification; "village" / "individual" get one per
    matching active farmer, so nobody outside the audience sees it. Farmers who already have this
    announcement's notification are skipped. Returns how many notifications were created.
    """
    if not announcement_is_due(a, today or local_today()):
        return 0
    existing = _linked_notifications(db, a.id)
    farmers = announcement_audience(db, a)
    if farmers is None:
        targets = [] if any(n.farmer_id is None for n in existing) else [None]
    else:
        have = {n.farmer_id for n in existing}
        targets = [f.id for f in farmers if f.id not in have]
    text = _notification_text(a)
    for farmer_id in targets:
        notif = models.Notification(cooperative_id=a.cooperative_id, farmer_id=farmer_id,
                                    category="announcement", **text)
        db.add(notif)
        db.flush()
        db.add(models.AnnouncementNotification(announcement_id=a.id, notification_id=notif.id))
    return len(targets)


def _delete_notification(db: Session, notif: models.Notification) -> None:
    db.query(models.NotificationRead).filter(
        models.NotificationRead.notification_id == notif.id).delete(synchronize_session=False)
    db.query(models.AnnouncementNotification).filter(
        models.AnnouncementNotification.notification_id == notif.id).delete(synchronize_session=False)
    db.delete(notif)


def withdraw_announcement(db: Session, a: models.Announcement) -> None:
    """Unpublished / rescheduled / re-targeted / deleted: remove the notifications nobody has read yet
    (the shared broadcast one included) and cancel SMS still waiting in the queue. Notifications a
    farmer already read stay in their history, no longer linked to the announcement."""
    for notif in _linked_notifications(db, a.id):
        if notif.farmer_id is None or not notif.is_read:
            _delete_notification(db, notif)
    db.query(models.AnnouncementNotification).filter(
        models.AnnouncementNotification.announcement_id == a.id).delete(synchronize_session=False)
    db.query(models.SMSNotificationJob).filter(
        models.SMSNotificationJob.cooperative_id == a.cooperative_id,
        models.SMSNotificationJob.source_type == "announcement",
        models.SMSNotificationJob.source_id == a.id,
        models.SMSNotificationJob.status == "queued",
    ).update({"status": "cancelled", "updated_at": utcnow()}, synchronize_session=False)


def deliver_due_announcements(db: Session, cooperative_id: int, background_tasks: Optional[BackgroundTasks] = None) -> None:
    """Announcements saved with a FUTURE publish date are delivered the first time anyone of the
    cooperative loads notifications or announcements on/after that date (there is no scheduler).
    Ones that were already due when saved were delivered right then and are skipped here."""
    today = local_today()
    candidates = db.query(models.Announcement).filter(
        models.Announcement.cooperative_id == cooperative_id,
        models.Announcement.is_published == True,
        models.Announcement.publish_date <= today,
        (models.Announcement.expiry_date == None) | (models.Announcement.expiry_date >= today),
    ).all()
    delivered = []
    for a in candidates:
        saved_on = a.created_at.date() if a.created_at else None
        if saved_on is not None and a.publish_date <= saved_on:
            continue
        if db.query(models.AnnouncementNotification.id).filter(
                models.AnnouncementNotification.announcement_id == a.id).first():
            continue
        if deliver_announcement(db, a, today):
            delivered.append(a)
    if not delivered:
        return
    db.commit()
    for a in delivered:
        if a.sms_notify and background_tasks is not None:
            background_tasks.add_task(queue_announcement_sms_jobs, a.id, a.cooperative_id)


def _validated_target(db: Session, cooperative_id: int, audience: str, village: Optional[str],
                      farmer_id: Optional[int]) -> Tuple[Optional[str], Optional[int]]:
    """(target_village, target_farmer_id) to store for the audience; the target is required."""
    if audience == "all":
        return None, None
    if audience == "village":
        clean = " ".join((village or "").split())
        if not clean:
            raise HTTPException(status_code=422, detail="Select the village for a village announcement.")
        return clean, None
    if audience == "individual":
        if not farmer_id:
            raise HTTPException(status_code=422, detail="Select the farmer for an individual announcement.")
        farmer = db.query(models.Farmer).filter(
            models.Farmer.id == farmer_id, models.Farmer.cooperative_id == cooperative_id).first()
        if not farmer:
            raise HTTPException(status_code=404, detail="Farmer not found in your cooperative.")
        return None, farmer.id
    raise HTTPException(status_code=422, detail="target_audience must be all, village or individual.")


# =====================================================================
# Endpoints
# =====================================================================
@router.get("", response_model=List[schemas.AnnouncementResponse])
def get_announcements(
    background_tasks: BackgroundTasks,
    category: Optional[str] = None,
    include_archived: bool = False,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """
    Returns announcements for the authenticated user.
    - Farmers: receives active, published announcements tailored to their cooperative & audience.
    - Admins: receives all cooperative announcements with administrative status.
    """
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")
    today = local_today()
    deliver_due_announcements(db, coop_id, background_tasks)

    query = db.query(models.Announcement).filter(models.Announcement.cooperative_id == coop_id)

    if category:
        query = query.filter(models.Announcement.category == category)

    if role == "farmer":
        farmer = db.query(models.Farmer).filter(
            models.Farmer.id == payload.get("user_id"),
            models.Farmer.cooperative_id == coop_id
        ).first()
        if not farmer:
            raise HTTPException(status_code=404, detail="Farmer profile not found.")

        # Farmer must only see published announcements whose publish date has arrived
        query = query.filter(
            models.Announcement.is_published == True,
            models.Announcement.publish_date <= today
        )

        # Expiry filtering
        if not include_archived:
            query = query.filter(
                (models.Announcement.expiry_date == None) | (models.Announcement.expiry_date >= today)
            )

        # Audience targeting: all, matching village (ignoring case/spaces), or matching farmer id
        announcements = query.order_by(models.Announcement.publish_date.desc(), models.Announcement.id.desc()).all()
        my_village = normalize_village(farmer.village)
        filtered = []
        for a in announcements:
            if a.target_audience == "all":
                filtered.append(a)
            elif a.target_audience == "village" and a.target_village and normalize_village(a.target_village) == my_village:
                filtered.append(a)
            elif a.target_audience == "individual" and a.target_farmer_id == farmer.id:
                filtered.append(a)
        return filtered

    return query.order_by(models.Announcement.created_at.desc()).all()


@router.post("", response_model=schemas.AnnouncementResponse, status_code=status.HTTP_201_CREATED)
def create_announcement(
    data: schemas.AnnouncementCreate,
    background_tasks: BackgroundTasks,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Creates a new scheme or announcement (cooperative admins only).

    Farmers are notified in-app (and by SMS when sms_notify is true) only once it is published and
    its publish date has arrived: right away, or - for a future publish date - on that date.
    """
    target_village, target_farmer_id = _validated_target(
        db, admin.cooperative_id, data.target_audience, data.target_village, data.target_farmer_id)
    pub_date = data.publish_date or local_today()
    if data.expiry_date and data.expiry_date < pub_date:
        raise HTTPException(status_code=422, detail="expiry_date cannot be before the publish date.")

    announcement = models.Announcement(
        cooperative_id=admin.cooperative_id,
        admin_id=admin.id,
        title=data.title,
        title_kn=data.title_kn or None,
        content=data.content,
        content_kn=data.content_kn or None,
        category=data.category,
        target_audience=data.target_audience,
        target_village=target_village,
        target_farmer_id=target_farmer_id,
        is_published=data.is_published,
        publish_date=pub_date,
        expiry_date=data.expiry_date,
        sms_notify=data.sms_notify,
        official_link=data.official_link or None,
        contact_info=data.contact_info or None
    )
    db.add(announcement)
    db.flush()
    deliver_announcement(db, announcement)
    db.commit()
    db.refresh(announcement)

    if announcement.sms_notify and announcement_is_due(announcement):
        background_tasks.add_task(queue_announcement_sms_jobs, announcement.id, admin.cooperative_id)

    return announcement


@router.put("/{announcement_id}", response_model=schemas.AnnouncementResponse)
def update_announcement(
    announcement_id: int,
    data: schemas.AnnouncementUpdate,
    background_tasks: BackgroundTasks,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Updates an existing announcement. Enforces cooperative ownership.

    Publishing a draft (or reaching its publish date) notifies farmers then; unpublishing or
    re-targeting withdraws the notifications nobody has read yet.
    """
    announcement = db.query(models.Announcement).filter(
        models.Announcement.id == announcement_id,
        models.Announcement.cooperative_id == admin.cooperative_id
    ).first()
    if not announcement:
        raise HTTPException(status_code=404, detail="Announcement not found in your cooperative.")

    today = local_today()
    was_due = announcement_is_due(announcement, today)
    old_target = (announcement.target_audience, normalize_village(announcement.target_village),
                  announcement.target_farmer_id)
    old_sms = bool(announcement.sms_notify)

    changes = data.model_dump(exclude_unset=True)
    for field, val in changes.items():
        if field in _NULLABLE_TEXT and val == "":
            val = None
        setattr(announcement, field, val)

    # Check the combined result, not just the fields that were sent.
    announcement.target_village, announcement.target_farmer_id = _validated_target(
        db, admin.cooperative_id, announcement.target_audience,
        announcement.target_village, announcement.target_farmer_id)
    if announcement.expiry_date and announcement.expiry_date < announcement.publish_date:
        raise HTTPException(status_code=422, detail="expiry_date cannot be before the publish date.")

    now_due = announcement_is_due(announcement, today)
    new_target = (announcement.target_audience, normalize_village(announcement.target_village),
                  announcement.target_farmer_id)
    target_changed = new_target != old_target

    if was_due and (not now_due or target_changed):
        withdraw_announcement(db, announcement)
    if changes.keys() & {"title", "title_kn", "content", "content_kn"}:
        text = _notification_text(announcement)
        for notif in _linked_notifications(db, announcement.id):
            for key, value in text.items():
                setattr(notif, key, value)
    if now_due:
        deliver_announcement(db, announcement, today)

    announcement.updated_at = utcnow()
    db.commit()
    db.refresh(announcement)

    if now_due and announcement.sms_notify and (not was_due or target_changed or not old_sms):
        background_tasks.add_task(queue_announcement_sms_jobs, announcement.id, admin.cooperative_id)
    return announcement


@router.delete("/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_announcement(
    announcement_id: int,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Deletes an announcement and withdraws its unread notifications and queued SMS.
    """
    announcement = db.query(models.Announcement).filter(
        models.Announcement.id == announcement_id,
        models.Announcement.cooperative_id == admin.cooperative_id
    ).first()
    if not announcement:
        raise HTTPException(status_code=404, detail="Announcement not found.")

    withdraw_announcement(db, announcement)
    db.delete(announcement)
    db.commit()
    return None
