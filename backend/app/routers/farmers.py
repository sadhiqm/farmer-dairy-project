import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.timeutil import local_today
from app.database import get_db
from app import models, schemas
from app.account_rules import (
    check_pin, clean_bank_account, clean_ifsc, clean_mobile, clean_postal_pin, delete_farmer_with_dependents,
    ensure_phone_free, farmer_clearance, normalize_mobile, require_text,
)
from app.money import q2
from app.security import (
    account_throttle_key, clear_account_lockouts, get_current_admin, get_current_farmer, get_current_manager,
    hash_password,
)

router = APIRouter(prefix="/farmers", tags=["Farmer Management"])

@router.get("", response_model=List[schemas.FarmerResponse])
def get_farmers(
    search: Optional[str] = None,
    village: Optional[str] = None,
    is_active: Optional[bool] = None,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Lists all farmers under the admin's cooperative with statistics."""
    query = db.query(models.Farmer).filter(models.Farmer.cooperative_id == admin.cooperative_id)

    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            (models.Farmer.full_name.ilike(s)) |
            (models.Farmer.farmer_uid.ilike(s)) |
            (models.Farmer.phone.ilike(s))
        )
    if village:
        query = query.filter(models.Farmer.village == village)
    if is_active is not None:
        query = query.filter(models.Farmer.is_active == is_active)

    farmers = query.order_by(models.Farmer.full_name.asc()).all()

    # Calculate statistics for each farmer (current month)
    today = local_today()
    start_of_month = today.replace(day=1)

    farmer_ids = [f.id for f in farmers]
    cattle_counts, monthly_litres, pending_amounts, unbilled_amounts = {}, {}, {}, {}
    if farmer_ids:
        cattle_counts = dict(db.query(models.Cattle.farmer_id, func.count(models.Cattle.id)).filter(
            models.Cattle.farmer_id.in_(farmer_ids)
        ).group_by(models.Cattle.farmer_id).all())
        monthly_litres = dict(db.query(
            models.MilkCollection.farmer_id, func.sum(models.MilkCollection.quantity_litres)
        ).filter(
            models.MilkCollection.farmer_id.in_(farmer_ids),
            models.MilkCollection.collection_date >= start_of_month
        ).group_by(models.MilkCollection.farmer_id).all())
        pending_amounts = dict(db.query(
            models.MilkCollection.farmer_id, func.sum(models.MilkCollection.total_amount)
        ).filter(
            models.MilkCollection.farmer_id.in_(farmer_ids),
            models.MilkCollection.payment_status != "settled"
        ).group_by(models.MilkCollection.farmer_id).all())
        # Not yet billed at all (what "Generate bill" would pick up); pending_payout above also
        # includes billed-but-unpaid milk.
        unbilled_amounts = dict(db.query(
            models.MilkCollection.farmer_id, func.sum(models.MilkCollection.total_amount)
        ).filter(
            models.MilkCollection.farmer_id.in_(farmer_ids),
            models.MilkCollection.payment_status == "pending"
        ).group_by(models.MilkCollection.farmer_id).all())

    result = []
    for f in farmers:
        resp = schemas.FarmerResponse.model_validate(f)
        resp.cattle_count = cattle_counts.get(f.id, 0)
        resp.total_litres_month = round(monthly_litres.get(f.id) or 0.0, 1)
        resp.pending_payout = q2(pending_amounts.get(f.id) or 0.0)
        resp.unbilled_amount = q2(unbilled_amounts.get(f.id) or 0.0)
        result.append(resp)

    return result

@router.get("/villages", response_model=List[str])
def get_cooperative_villages(
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Returns distinct villages for the admin's cooperative."""
    rows = db.query(models.Farmer.village).filter(
        models.Farmer.cooperative_id == admin.cooperative_id
    ).distinct().all()
    return sorted([r[0] for r in rows if r[0]])

@router.post("", response_model=schemas.FarmerResponse, status_code=status.HTTP_201_CREATED)
def create_farmer(
    data: schemas.FarmerCreate,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Registers a new farmer under the authenticated cooperative."""
    uid = require_text(data.farmer_uid, "Farmer UID", 50).upper()
    if " " in uid:
        raise HTTPException(status_code=422, detail="Farmer UID must not contain spaces.")
    full_name = require_text(data.full_name, "Full name", 150)
    village = require_text(data.village, "Village", 100)
    phone = clean_mobile(data.phone)
    check_pin(data.initial_pin)
    # UIDs are unique across the whole system (database constraint), not only per cooperative.
    existing = db.query(models.Farmer).filter(models.Farmer.farmer_uid == uid).first()
    if existing:
        detail = (f"A farmer with UID '{uid}' already exists in your cooperative."
                  if existing.cooperative_id == admin.cooperative_id else f"Farmer UID '{uid}' is already in use.")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
    ensure_phone_free(db, admin.cooperative_id, phone)

    farmer = models.Farmer(
        cooperative_id=admin.cooperative_id,
        farmer_uid=uid,
        full_name=full_name,
        phone=phone,
        village=village,
        pin_code=clean_postal_pin(data.pin_code),
        bank_account_no=clean_bank_account(data.bank_account_no),
        ifsc_code=clean_ifsc(data.ifsc_code),
        is_active=True
    )
    db.add(farmer)
    db.flush()

    # Create account with PIN
    account = models.FarmerAccount(
        farmer_id=farmer.id,
        pin_hash=hash_password(data.initial_pin),
        language_preference="en"
    )
    db.add(account)

    # Initial Welcome Notification
    notif = models.Notification(
        cooperative_id=admin.cooperative_id,
        farmer_id=farmer.id,
        title="Welcome to DairySathi!",
        title_kn="ಡೈರಿಸಾಥಿಗೆ ಸ್ವಾಗತ!",
        message=f"Welcome {farmer.full_name}! Your membership ID is {farmer.farmer_uid}. You can now view milk collections and cattle care reminders.",
        message_kn=f"ಸ್ವಾಗತ {farmer.full_name}! ನಿಮ್ಮ ಸದಸ್ಯತ್ವ ಸಂಖ್ಯೆ {farmer.farmer_uid}. ನಿಮ್ಮ ಹಾಲು ಸಂಗ್ರಹ ಹಾಗೂ ಹಸುಗಳ ಆರೈಕೆ ಮಾಹಿತಿ ಇಲ್ಲಿದೆ.",
        category="announcement"
    )
    db.add(notif)

    db.commit()
    db.refresh(farmer)

    resp = schemas.FarmerResponse.model_validate(farmer)
    resp.cattle_count = 0
    resp.total_litres_month = 0.0
    resp.pending_payout = 0.0
    return resp

@router.get("/{farmer_id}", response_model=schemas.FarmerResponse)
def get_farmer_details(
    farmer_id: int,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    farmer = db.query(models.Farmer).filter(
        models.Farmer.id == farmer_id,
        models.Farmer.cooperative_id == admin.cooperative_id
    ).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer not found in your cooperative")

    cattle_count = db.query(func.count(models.Cattle.id)).filter(models.Cattle.farmer_id == farmer.id).scalar() or 0
    pending_amount = db.query(func.sum(models.MilkCollection.total_amount)).filter(
        models.MilkCollection.farmer_id == farmer.id,
        models.MilkCollection.payment_status != "settled"
    ).scalar() or 0.0
    unbilled_amount = db.query(func.sum(models.MilkCollection.total_amount)).filter(
        models.MilkCollection.farmer_id == farmer.id,
        models.MilkCollection.payment_status == "pending"
    ).scalar() or 0.0

    resp = schemas.FarmerResponse.model_validate(farmer)
    resp.cattle_count = cattle_count
    resp.pending_payout = q2(pending_amount)
    resp.unbilled_amount = q2(unbilled_amount)
    return resp

@router.put("/{farmer_id}", response_model=schemas.FarmerResponse)
def update_farmer(
    farmer_id: int,
    data: schemas.FarmerUpdate,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    farmer = db.query(models.Farmer).filter(
        models.Farmer.id == farmer_id,
        models.Farmer.cooperative_id == admin.cooperative_id
    ).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer not found")

    if data.full_name is not None:
        farmer.full_name = require_text(data.full_name, "Full name", 150)
    if data.village is not None:
        farmer.village = require_text(data.village, "Village", 100)
    if data.pin_code is not None:
        farmer.pin_code = clean_postal_pin(data.pin_code)
    if data.bank_account_no is not None:
        farmer.bank_account_no = clean_bank_account(data.bank_account_no)
    if data.ifsc_code is not None:
        farmer.ifsc_code = clean_ifsc(data.ifsc_code)
    if data.sms_enabled is not None:
        farmer.sms_enabled = data.sms_enabled

    becomes_active = data.is_active is True and not farmer.is_active
    if data.is_active is False and farmer.is_active:
        # Deactivation only after the farmer's money is fully cleared.
        clearance = farmer_clearance(db, farmer)
        if not clearance["can_deactivate"]:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="Cannot deactivate yet: " + " ".join(clearance["blockers"]))
        farmer.is_active = False
    elif becomes_active:
        farmer.is_active = True

    if data.phone is not None:
        phone = clean_mobile(data.phone)
        if phone != normalize_mobile(farmer.phone) or becomes_active:
            if farmer.is_active:
                ensure_phone_free(db, farmer.cooperative_id, phone, exclude_farmer_id=farmer.id)
        farmer.phone = phone
    elif becomes_active:
        # Reactivating: the number may meanwhile belong to another active farmer.
        current = normalize_mobile(farmer.phone)
        if current:
            ensure_phone_free(db, farmer.cooperative_id, current, exclude_farmer_id=farmer.id)

    db.commit()
    db.refresh(farmer)
    return schemas.FarmerResponse.model_validate(farmer)


@router.get("/{farmer_id}/clearance")
def get_farmer_clearance(
    farmer_id: int,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """What still has to be billed or paid before this farmer can be deactivated, and whether
    the farmer can be deleted outright (only when no milk or bills were ever recorded)."""
    return farmer_clearance(db, _own_farmer(db, admin, farmer_id))


@router.post("/{farmer_id}/reset-pin")
def reset_farmer_pin(
    farmer_id: int,
    data: schemas.FarmerPinReset,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Sets a new login PIN (e.g. the farmer forgot it) and lifts any failed-login lockout."""
    farmer = _own_farmer(db, admin, farmer_id)
    check_pin(data.new_pin)
    if farmer.account:
        farmer.account.pin_hash = hash_password(data.new_pin)
    else:
        db.add(models.FarmerAccount(farmer_id=farmer.id, pin_hash=hash_password(data.new_pin), language_preference="en"))
    db.add(models.Notification(
        cooperative_id=farmer.cooperative_id, farmer_id=farmer.id, category="announcement",
        title="Login PIN changed", title_kn="ಲಾಗಿನ್ ಪಿನ್ ಬದಲಾಗಿದೆ",
        message="Your login PIN was reset by the cooperative office. If you did not ask for this, contact the office.",
        message_kn="ನಿಮ್ಮ ಲಾಗಿನ್ ಪಿನ್ ಅನ್ನು ಸಹಕಾರ ಸಂಘದ ಕಚೇರಿ ಬದಲಾಯಿಸಿದೆ. ನೀವು ಕೇಳದಿದ್ದರೆ ಕಚೇರಿಯನ್ನು ಸಂಪರ್ಕಿಸಿ.",
    ))
    db.commit()
    code = farmer.cooperative.code if farmer.cooperative else ""
    clear_account_lockouts(*account_throttle_key("farmer", farmer.id))
    for ident in {farmer.farmer_uid, farmer.phone}:
        clear_account_lockouts("farmer", code, ident)
    return {"message": f"PIN reset for {farmer.full_name} ({farmer.farmer_uid}). Share the new PIN with the farmer."}


@router.delete("/{farmer_id}")
def delete_farmer(
    farmer_id: int,
    admin: models.AdminUser = Depends(get_current_manager),
    db: Session = Depends(get_db)
):
    """Deletes a farmer registered by mistake. Farmers with any milk record or bill are kept for the
    ledger and must be deactivated instead."""
    farmer = _own_farmer(db, admin, farmer_id)
    clearance = farmer_clearance(db, farmer)
    if not clearance["can_delete"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(f"{farmer.farmer_uid} has {clearance['milk_records_total']} milk record(s) and "
                    f"{clearance['bills_total']} bill(s), which must stay in the ledger. Deactivate the farmer instead."))
    label = f"{farmer.full_name} ({farmer.farmer_uid})"
    delete_farmer_with_dependents(db, farmer)
    db.commit()
    return {"message": f"Deleted {label}."}


def _own_farmer(db: Session, admin: models.AdminUser, farmer_id: int) -> models.Farmer:
    farmer = db.query(models.Farmer).filter(
        models.Farmer.id == farmer_id, models.Farmer.cooperative_id == admin.cooperative_id).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer not found")
    return farmer

@router.put("/me/language")
def update_farmer_language(
    language: str = Query(..., pattern="^(en|kn)$"),
    farmer: models.Farmer = Depends(get_current_farmer),
    db: Session = Depends(get_db)
):
    account = farmer.account
    if account:
        account.language_preference = language
        db.commit()
    return {"message": "Language preference updated", "language": language}
