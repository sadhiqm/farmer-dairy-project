"""Rules for creating, changing, deactivating and deleting farmer and staff accounts.

Deactivating a farmer is only allowed once their money is fully cleared: no milk waiting to be
billed and no bill that is still pending payment, on hold or failed. Deleting is only for accounts
created by mistake (no milk, bills or staff activity); anything with history is deactivated instead,
so ledgers, passbooks and audit trails stay intact.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models
from app.money import money_sum

OPEN_BILL_STATUSES = ("approved", "on_hold", "failed")
BILL_STATUS_LABELS = {"approved": "pending payment", "on_hold": "on hold", "failed": "payment failed"}
ADMIN_ROLES = ("admin", "supervisor")

_IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_BANK_ACCOUNT = re.compile(r"^\d{9,18}$")
_POSTAL_PIN = re.compile(r"^[1-9]\d{5}$")
_USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{2,49}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ----------------------------- field validation -----------------------------

def normalize_mobile(raw: Optional[str]) -> Optional[str]:
    """Indian mobile -> its 10 digits ('+91 98450-12345' -> '9845012345'); None if not a mobile."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else None


def _bad(message: str):
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message)


def require_text(value: Optional[str], label: str, max_len: int) -> str:
    text = (value or "").strip()
    if not text:
        _bad(f"{label} is required.")
    if len(text) > max_len:
        _bad(f"{label} must be at most {max_len} characters.")
    return text


def clean_mobile(raw: Optional[str]) -> str:
    phone = normalize_mobile(raw)
    if not phone:
        _bad("Enter a valid 10-digit Indian mobile number (starting with 6, 7, 8 or 9).")
    return phone


def clean_optional(value: Optional[str], pattern: re.Pattern, message: str, upper: bool = False) -> str:
    text = re.sub(r"\s", "", value or "")
    if upper:
        text = text.upper()
    if text and not pattern.fullmatch(text):
        _bad(message)
    return text


def clean_ifsc(value: Optional[str]) -> str:
    return clean_optional(value, _IFSC, "IFSC code must look like SBIN0001234 (4 letters, 0, then 6 letters/digits).", upper=True)


def clean_bank_account(value: Optional[str]) -> str:
    return clean_optional(value, _BANK_ACCOUNT, "Bank account number must be 9 to 18 digits.")


def clean_postal_pin(value: Optional[str]) -> str:
    return clean_optional(value, _POSTAL_PIN, "Postal PIN code must be 6 digits.")


def clean_username(value: Optional[str]) -> str:
    name = (value or "").strip().lower()
    if not _USERNAME.fullmatch(name):
        _bad("Username must be 3-50 characters: letters, digits, dot, dash or underscore, starting with a letter or digit.")
    return name


def clean_email(value: Optional[str]) -> str:
    email = (value or "").strip().lower()
    if len(email) > 150 or not _EMAIL.fullmatch(email):
        _bad("Enter a valid email address.")
    return email


def check_password_strength(password: str, username: str = "") -> None:
    if len(password) < 8 or len(password) > 128:
        _bad("Password must be 8 to 128 characters.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        _bad("Password must contain at least one letter and one digit.")
    if username and username.lower() in password.lower():
        _bad("Password must not contain the username.")


def is_strong_password(password: str, username: str = "") -> bool:
    try:
        check_password_strength(password, username)
        return True
    except HTTPException:
        return False


def check_pin(pin: str) -> None:
    if not re.fullmatch(r"\d{4}", pin or ""):
        _bad("PIN must be exactly 4 digits.")
    if len(set(pin)) == 1 or pin in ("1234", "4321", "0123", "9876"):
        _bad("Choose a less guessable PIN (not 1111, 1234, ...).")


# ----------------------------- farmers -----------------------------

def ensure_phone_free(db: Session, cooperative_id: int, phone: str, exclude_farmer_id: Optional[int] = None) -> None:
    """Farmers log in with their phone number, so two ACTIVE farmers of a cooperative must not share one.

    A deactivated farmer's number may be reused (e.g. a family member takes over the membership).
    """
    query = db.query(models.Farmer).filter(
        models.Farmer.cooperative_id == cooperative_id, models.Farmer.is_active == True)
    if exclude_farmer_id is not None:
        query = query.filter(models.Farmer.id != exclude_farmer_id)
    for other in query.all():
        if normalize_mobile(other.phone) == phone:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Mobile number already used by active farmer {other.farmer_uid} ({other.full_name}).")


def farmer_clearance(db: Session, farmer: models.Farmer) -> Dict[str, Any]:
    """Everything that must be settled before a farmer can be deactivated, and whether they can be deleted."""
    pending = db.query(models.MilkCollection).filter(
        models.MilkCollection.farmer_id == farmer.id, models.MilkCollection.payment_status == "pending").all()
    unlinked = db.query(func.count(models.MilkCollection.id)).filter(
        models.MilkCollection.farmer_id == farmer.id,
        models.MilkCollection.payment_status == "approved",
        models.MilkCollection.settlement_id.is_(None)).scalar() or 0
    open_bills = db.query(models.PaymentSettlement).filter(
        models.PaymentSettlement.farmer_id == farmer.id,
        models.PaymentSettlement.status.in_(OPEN_BILL_STATUSES)).order_by(models.PaymentSettlement.period_start).all()
    milk_total = db.query(func.count(models.MilkCollection.id)).filter(models.MilkCollection.farmer_id == farmer.id).scalar() or 0
    bills_total = db.query(func.count(models.PaymentSettlement.id)).filter(models.PaymentSettlement.farmer_id == farmer.id).scalar() or 0

    unbilled_amount = money_sum(r.total_amount for r in pending)
    blockers: List[str] = []
    if pending:
        dates = sorted(r.collection_date for r in pending)
        blockers.append(f"{len(pending)} milk record(s) worth Rs {unbilled_amount:.2f} are not billed yet "
                        f"({dates[0]} to {dates[-1]}) - generate a bill for them in Payments & Settlements.")
    for bill in open_bills:
        blockers.append(f"Bill #{bill.id} ({bill.period_start} to {bill.period_end}, Rs {float(bill.approved_amount):.2f}) "
                        f"is {BILL_STATUS_LABELS[bill.status]} - mark it paid or cancel it.")
    if unlinked:
        blockers.append(f"{unlinked} milk record(s) are marked billed but belong to no bill - check them in Milk Collection.")

    return {
        "farmer_id": farmer.id,
        "is_active": bool(farmer.is_active),
        "unbilled_records": len(pending),
        "unbilled_amount": float(unbilled_amount),
        "open_bills": [{
            "id": b.id, "status": b.status, "status_label": BILL_STATUS_LABELS[b.status],
            "period_start": b.period_start, "period_end": b.period_end, "approved_amount": float(b.approved_amount),
        } for b in open_bills],
        "unlinked_billed_records": int(unlinked),
        "can_deactivate": not blockers,
        "blockers": blockers,
        "milk_records_total": int(milk_total),
        "bills_total": int(bills_total),
        "can_delete": milk_total == 0 and bills_total == 0,
    }


def delete_farmer_with_dependents(db: Session, farmer: models.Farmer) -> None:
    """Remove a farmer that has no milk or bills, plus rows that only make sense with the farmer.

    SMS delivery jobs keep their recipient name and number for the audit trail; only the link is cleared.
    """
    fid = farmer.id
    db.query(models.CattleReminder).filter(models.CattleReminder.farmer_id == fid).delete(synchronize_session=False)
    db.query(models.Cattle).filter(models.Cattle.farmer_id == fid).delete(synchronize_session=False)
    db.query(models.CattleRequest).filter(models.CattleRequest.farmer_id == fid).delete(synchronize_session=False)
    db.query(models.Notification).filter(models.Notification.farmer_id == fid).delete(synchronize_session=False)
    db.query(models.PassbookDownloadAudit).filter(models.PassbookDownloadAudit.farmer_id == fid).delete(synchronize_session=False)
    db.query(models.Announcement).filter(models.Announcement.target_farmer_id == fid).delete(synchronize_session=False)
    db.query(models.SMSNotificationJob).filter(models.SMSNotificationJob.farmer_id == fid).update(
        {"farmer_id": None}, synchronize_session=False)
    db.query(models.FarmerAccount).filter(models.FarmerAccount.farmer_id == fid).delete(synchronize_session=False)
    db.expire(farmer)
    db.query(models.Farmer).filter(models.Farmer.id == fid).delete(synchronize_session=False)


# ----------------------------- staff (admin users) -----------------------------

def admin_activity_count(db: Session, admin_id: int) -> int:
    """Records that name this staff member (who recorded milk, changed a bill, sent SMS, ...)."""
    checks = [
        (models.MilkCollection, models.MilkCollection.recorded_by_admin_id),
        (models.MilkRecordAudit, models.MilkRecordAudit.admin_id),
        (models.SettlementStatusHistory, models.SettlementStatusHistory.admin_id),
        (models.SMSCampaign, models.SMSCampaign.admin_id),
        (models.Announcement, models.Announcement.admin_id),
        (models.MilkRateRule, models.MilkRateRule.created_by_admin_id),
    ]
    return sum(db.query(func.count()).select_from(model).filter(column == admin_id).scalar() or 0 for model, column in checks)


def active_admin_count(db: Session, cooperative_id: int, exclude_id: Optional[int] = None) -> int:
    query = db.query(func.count(models.AdminUser.id)).filter(
        models.AdminUser.cooperative_id == cooperative_id,
        models.AdminUser.role == "admin",
        models.AdminUser.is_active == True)
    if exclude_id is not None:
        query = query.filter(models.AdminUser.id != exclude_id)
    return query.scalar() or 0
