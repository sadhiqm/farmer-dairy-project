from typing import List
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.database import get_db
from app import models, schemas
from app.security import get_current_user_payload
from app.timeutil import utcnow
from app.routers.announcements import deliver_due_announcements

router = APIRouter(prefix="/notifications", tags=["In-App Notifications"])

# Read state:
# - a farmer's own notification (farmer_id = that farmer) uses Notification.is_read;
# - a broadcast notification (farmer_id NULL, shown to every farmer of the cooperative) is read per
#   farmer, recorded in notification_reads, so one farmer reading it never marks it read for others.
# Admins have no read state of their own here: their mark-read calls never change what farmers see.


def _read_broadcast_ids(db: Session, farmer_id: int, notification_ids) -> set:
    if not notification_ids:
        return set()
    rows = db.query(models.NotificationRead.notification_id).filter(
        models.NotificationRead.farmer_id == farmer_id,
        models.NotificationRead.notification_id.in_(list(notification_ids)),
    ).all()
    return {r[0] for r in rows}


def _mark_broadcasts_read(db: Session, farmer_id: int, notification_ids) -> None:
    for nid in set(notification_ids) - _read_broadcast_ids(db, farmer_id, notification_ids):
        db.add(models.NotificationRead(notification_id=nid, farmer_id=farmer_id, read_at=utcnow()))
    try:
        db.commit()
    except IntegrityError:  # the same farmer marked it read in another tab at the same moment
        db.rollback()


@router.get("", response_model=List[schemas.NotificationResponse])
def get_notifications(
    background_tasks: BackgroundTasks,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")
    deliver_due_announcements(db, coop_id, background_tasks)  # scheduled announcements whose day has come

    query = db.query(models.Notification).filter(models.Notification.cooperative_id == coop_id)

    if role != "farmer":
        return query.order_by(models.Notification.created_at.desc(), models.Notification.id.desc()).limit(50).all()

    farmer_id = payload.get("user_id")
    query = query.filter((models.Notification.farmer_id == farmer_id) | (models.Notification.farmer_id == None))
    notifications = query.order_by(models.Notification.created_at.desc(), models.Notification.id.desc()).limit(50).all()

    read = _read_broadcast_ids(db, farmer_id, [n.id for n in notifications if n.farmer_id is None])
    result = []
    for n in notifications:
        resp = schemas.NotificationResponse.model_validate(n)
        if n.farmer_id is None:
            resp.is_read = n.id in read
        result.append(resp)
    return result


@router.put("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    notif = db.query(models.Notification).filter(
        models.Notification.id == notification_id,
        models.Notification.cooperative_id == payload.get("cooperative_id")
    ).first()
    if payload.get("role") != "farmer":
        if not notif:
            raise HTTPException(status_code=404, detail="Notification not found.")
        return {"status": "success"}  # admins never change a farmer's read state

    farmer_id = payload.get("user_id")
    # Farmers may only touch their own notifications and the cooperative's broadcasts.
    if not notif or (notif.farmer_id is not None and notif.farmer_id != farmer_id):
        raise HTTPException(status_code=404, detail="Notification not found.")
    if notif.farmer_id is None:
        _mark_broadcasts_read(db, farmer_id, [notif.id])
    else:
        notif.is_read = True
        db.commit()
    return {"status": "success"}


@router.post("/read-all")
def mark_all_read(
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    coop_id = payload.get("cooperative_id")
    if payload.get("role") != "farmer":
        return {"status": "success"}  # admins never change farmers' read state

    farmer_id = payload.get("user_id")
    db.query(models.Notification).filter(
        models.Notification.cooperative_id == coop_id,
        models.Notification.farmer_id == farmer_id,
        models.Notification.is_read == False,
    ).update({"is_read": True}, synchronize_session=False)
    db.commit()

    broadcast_ids = [row[0] for row in db.query(models.Notification.id).filter(
        models.Notification.cooperative_id == coop_id,
        models.Notification.farmer_id == None,
    ).all()]
    _mark_broadcasts_read(db, farmer_id, broadcast_ids)
    return {"status": "success"}
