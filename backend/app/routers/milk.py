import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy import case, func, or_
from app.database import get_db
from app import models, schemas
from app.security import get_current_admin, get_current_user_payload
from app.money import calc_amount, q2
from app.routers.rates import compute_rate, resolve_rate_rule
from app.timeutil import utcnow, local_today

router = APIRouter(prefix="/milk", tags=["Milk Collection Management"])

@router.get("", response_model=List[schemas.MilkCollectionResponse])
def get_collections(
    farmer_id: Optional[int] = None,
    search: Optional[str] = None,
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    session: Optional[str] = None,
    record_status: Optional[str] = None,
    payment_status: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """
    Retrieves authorized milk collections with multi-criteria filtering.
    Farmers are strictly restricted to their own authenticated farmer ID.
    Admins are strictly isolated to their authenticated cooperative.
    """
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")

    query = db.query(models.MilkCollection).join(models.Farmer).filter(
        models.MilkCollection.cooperative_id == coop_id
    )

    if role == "farmer":
        user_farmer_id = payload.get("user_id")
        query = query.filter(models.MilkCollection.farmer_id == user_farmer_id)
    elif farmer_id:
        # Validate that the requested farmer belongs to this admin's cooperative
        farmer_target = db.query(models.Farmer).filter(
            models.Farmer.id == farmer_id,
            models.Farmer.cooperative_id == coop_id
        ).first()
        if not farmer_target:
            raise HTTPException(status_code=404, detail="Farmer not found in your cooperative.")
        query = query.filter(models.MilkCollection.farmer_id == farmer_id)

    # Search filter (Name, UID, or Phone)
    if search:
        search_term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                models.Farmer.full_name.ilike(search_term),
                models.Farmer.farmer_uid.ilike(search_term),
                models.Farmer.phone.ilike(search_term)
            )
        )

    if start_date:
        query = query.filter(models.MilkCollection.collection_date >= start_date)
    if end_date:
        query = query.filter(models.MilkCollection.collection_date <= end_date)
    if session:
        query = query.filter(models.MilkCollection.session == session.lower())
    if record_status:
        query = query.filter(models.MilkCollection.record_status == record_status)
    else:
        query = query.filter(models.MilkCollection.record_status != "void")  # removed entries only on request
    if payment_status:
        query = query.filter(models.MilkCollection.payment_status == payment_status)

    collections = query.order_by(
        models.MilkCollection.collection_date.desc(),
        models.MilkCollection.session.desc(),
        models.MilkCollection.id.desc()
    ).offset(offset).limit(limit).all()

    result = []
    for c in collections:
        resp = schemas.MilkCollectionResponse.model_validate(c)
        resp.farmer_name = c.farmer.full_name if c.farmer else None
        resp.farmer_uid = c.farmer.farmer_uid if c.farmer else None
        resp.audits = [schemas.MilkAuditResponse.model_validate(a) for a in c.audits]
        result.append(resp)

    return result


@router.get("/summary", response_model=schemas.MilkHistorySummaryResponse)
def get_collections_summary(
    farmer_id: Optional[int] = None,
    search: Optional[str] = None,
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    session: Optional[str] = None,
    payment_status: Optional[str] = None,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """
    Returns aggregated summary totals (total litres, total milk value, morning/evening split)
    directly computed from authorized database records. Accepts the same filters as GET /milk,
    so the totals always describe exactly the listed records.
    """
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")

    query = db.query(models.MilkCollection).join(models.Farmer).filter(
        models.MilkCollection.cooperative_id == coop_id,
        models.MilkCollection.record_status != "void"
    )
    if search and role != "farmer":
        term = f"%{search.strip()}%"
        query = query.filter(or_(models.Farmer.full_name.ilike(term), models.Farmer.farmer_uid.ilike(term),
                                 models.Farmer.phone.ilike(term)))
    if payment_status:
        query = query.filter(models.MilkCollection.payment_status == payment_status)

    if role == "farmer":
        user_farmer_id = payload.get("user_id")
        query = query.filter(models.MilkCollection.farmer_id == user_farmer_id)
    elif farmer_id:
        if not db.query(models.Farmer.id).filter(
            models.Farmer.id == farmer_id, models.Farmer.cooperative_id == coop_id
        ).first():
            raise HTTPException(status_code=404, detail="Farmer not found in your cooperative.")
        query = query.filter(models.MilkCollection.farmer_id == farmer_id)

    if start_date:
        query = query.filter(models.MilkCollection.collection_date >= start_date)
    if end_date:
        query = query.filter(models.MilkCollection.collection_date <= end_date)
    if session:
        query = query.filter(models.MilkCollection.session == session.lower())

    MC = models.MilkCollection
    agg = query.with_entities(
        func.coalesce(func.sum(MC.quantity_litres), 0.0),
        func.coalesce(func.sum(MC.total_amount), 0.0),
        func.count(MC.id),
        func.coalesce(func.sum(case((MC.session == "morning", MC.quantity_litres), else_=0.0)), 0.0),
        func.coalesce(func.sum(case((MC.session == "evening", MC.quantity_litres), else_=0.0)), 0.0),
    ).one()
    total_litres, total_amount, total_records, morning_litres, evening_litres = (
        float(agg[0]), float(agg[1]), int(agg[2]), float(agg[3]), float(agg[4])
    )

    return schemas.MilkHistorySummaryResponse(
        total_litres=round(total_litres, 1),
        total_amount=q2(total_amount),
        total_records=total_records,
        morning_litres=round(morning_litres, 1),
        evening_litres=round(evening_litres, 1)
    )


@router.get("/today")
def get_today_collection_summary(
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """Returns today's morning and evening collection summary for dashboard."""
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")
    today = local_today()

    query = db.query(models.MilkCollection).filter(
        models.MilkCollection.cooperative_id == coop_id,
        models.MilkCollection.collection_date == today,
        models.MilkCollection.record_status != "void"
    )

    if role == "farmer":
        user_farmer_id = payload.get("user_id")
        query = query.filter(models.MilkCollection.farmer_id == user_farmer_id)

    MC = models.MilkCollection
    agg = query.with_entities(
        func.coalesce(func.sum(case((MC.session == "morning", MC.quantity_litres), else_=0.0)), 0.0),
        func.coalesce(func.sum(case((MC.session == "evening", MC.quantity_litres), else_=0.0)), 0.0),
        func.coalesce(func.sum(MC.total_amount), 0.0),
        func.count(MC.id),
    ).one()
    morning_litres, evening_litres, total_amount, total_entries = (
        float(agg[0]), float(agg[1]), float(agg[2]), int(agg[3])
    )
    total_litres = morning_litres + evening_litres

    return {
        "date": today.isoformat(),
        "total_litres": round(total_litres, 1),
        "morning_litres": round(morning_litres, 1),
        "evening_litres": round(evening_litres, 1),
        "total_amount": q2(total_amount),
        "total_entries": total_entries
    }

@router.get("/{collection_id}", response_model=schemas.MilkCollectionResponse)
def get_single_collection(
    collection_id: int,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """
    Retrieves a single milk collection record with strict access control.
    Farmers can only view their own records; admins can only view their cooperative's records.
    """
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")

    collection = db.query(models.MilkCollection).filter(
        models.MilkCollection.id == collection_id,
        models.MilkCollection.cooperative_id == coop_id
    ).first()

    if not collection:
        raise HTTPException(status_code=404, detail="Milk collection record not found.")

    if role == "farmer" and collection.farmer_id != payload.get("user_id"):
        raise HTTPException(status_code=403, detail="Access denied. You can only view your own records.")

    resp = schemas.MilkCollectionResponse.model_validate(collection)
    resp.farmer_name = collection.farmer.full_name if collection.farmer else None
    resp.farmer_uid = collection.farmer.farmer_uid if collection.farmer else None
    resp.audits = [schemas.MilkAuditResponse.model_validate(a) for a in collection.audits]
    return resp


@router.post("", response_model=schemas.MilkCollectionResponse, status_code=status.HTTP_201_CREATED)
def record_milk_collection(
    data: schemas.MilkCollectionCreate,
    allow_duplicate: bool = False,
    overwrite: bool = False,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Records a new milk collection for a farmer with authoritative backend rate calculation,
    strict input validation, duplicate prevention, and instant farmer portal synchronization.
    """
    # 1. Quantity (0.1 - 1000 L) and fat/SNF ranges are validated by MilkCollectionCreate.

    # 2. Session validation
    norm_session = data.session.lower().strip()
    if norm_session not in ["morning", "evening"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Session must be either 'morning' or 'evening'."
        )

    # 3. Collection date validation (today or earlier)
    if data.collection_date > local_today():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Collection date cannot be in the future."
        )

    fat = data.fat_percentage
    snf = data.snf_percentage

    # 5. Verify farmer belongs to admin's cooperative
    farmer = db.query(models.Farmer).filter(
        models.Farmer.id == data.farmer_id,
        models.Farmer.cooperative_id == admin.cooperative_id
    ).first()

    if not farmer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Farmer not found in your cooperative."
        )
    if not farmer.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Farmer membership is inactive. Cannot record milk collection."
        )

    # 6. Duplicate check
    existing = db.query(models.MilkCollection).filter(
        models.MilkCollection.cooperative_id == admin.cooperative_id,
        models.MilkCollection.farmer_id == data.farmer_id,
        models.MilkCollection.collection_date == data.collection_date,
        models.MilkCollection.session == norm_session
    ).first()

    session_label = "Morning" if norm_session == "morning" else "Evening"
    if existing and existing.payment_status in ("approved", "settled"):
        # Say so straight away instead of offering an overwrite that can only fail.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(f"{farmer.full_name} already has a {session_label.lower()} record on {data.collection_date} "
                    "and it is already billed, so it cannot be replaced. Cancel the bill first if it is wrong.")
        )
    # A removed (voided) entry frees its slot: the new entry simply takes its place.
    replace_existing = bool(existing and (allow_duplicate or overwrite or existing.record_status == "void"))
    if existing and not replace_existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate entry: A record already exists for {farmer.full_name} on {data.collection_date} ({session_label} session). Duplicate attempts are prevented to protect ledger integrity."
        )

    # Rate rule effective on the collection date (same resolver used by corrections)
    rule = resolve_rate_rule(db, admin.cooperative_id, data.collection_date)

    calc_fat = fat if fat is not None else rule.base_fat
    calc_snf = snf if snf is not None else rule.base_snf

    # Authoritative server-side calculation
    rate = compute_rate(rule, calc_fat, calc_snf)
    amount = calc_amount(data.quantity_litres, rate)

    if replace_existing:
        db.add(models.MilkRecordAudit(
            collection_id=existing.id,
            admin_id=admin.id,
            previous_quantity=existing.quantity_litres,
            new_quantity=data.quantity_litres,
            previous_fat=existing.fat_percentage,
            new_fat=fat,
            previous_snf=existing.snf_percentage,
            new_snf=snf,
            previous_rate=existing.rate_per_litre,
            new_rate=rate,
            previous_amount=existing.total_amount,
            new_amount=amount,
            reason=("New entry in place of a removed one" if existing.record_status == "void"
                    else "Confirmed overwrite of existing session record")
        ))
        existing.quantity_litres = data.quantity_litres
        existing.fat_percentage = fat
        existing.snf_percentage = snf
        existing.rate_per_litre = rate
        existing.total_amount = amount
        existing.rate_rule_id = rule.id
        existing.calculation_method = rule.calculation_method
        existing.record_status = "corrected"
        existing.payment_status = "pending"
        existing.correction_reason = "Admin overwrite of duplicate session"
        existing.recorded_by_admin_id = admin.id
        if data.notes:
            existing.notes = data.notes
        collection = existing
    else:
        collection = models.MilkCollection(
            cooperative_id=admin.cooperative_id,
            farmer_id=data.farmer_id,
            collection_date=data.collection_date,
            session=norm_session,
            quantity_litres=data.quantity_litres,
            fat_percentage=fat,
            snf_percentage=snf,
            rate_per_litre=rate,
            total_amount=amount,
            rate_rule_id=rule.id,
            calculation_method=rule.calculation_method,
            record_status="recorded",
            payment_status="pending",
            recorded_by_admin_id=admin.id,
            notes=data.notes
        )
        db.add(collection)

    try:
        db.flush()
    except IntegrityError:
        # Someone saved the same farmer/date/session a moment ago (two clerks, or a double tap).
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate entry: A record was just saved for {farmer.full_name} on {data.collection_date} ({session_label} session). Refresh to see it."
        )

    # 8. Automatic Farmer Notification for Synchronization
    session_kn = "ಬೆಳಿಗ್ಗೆ" if norm_session == "morning" else "ಸಂಜೆ"
    session_en = norm_session.capitalize()
    notif = models.Notification(
        cooperative_id=admin.cooperative_id,
        farmer_id=farmer.id,
        title="Milk Recorded" if not replace_existing else "Milk Record Updated",
        title_kn="ಹಾಲು ಸಂಗ್ರಹ ದಾಖಲಾಗಿದೆ" if not replace_existing else "ಹಾಲು ದಾಖಲೆ ನವೀಕರಿಸಲಾಗಿದೆ",
        message=f"{data.quantity_litres:.1f}L recorded for {data.collection_date} ({session_en}). Rate: ₹{rate:.2f}/L, Milk Value: ₹{amount:.2f}.",
        message_kn=f"{data.collection_date} ({session_kn}) ಕ್ಕೆ {data.quantity_litres:.1f} ಲೀಟರ್ ಹಾಲು ದಾಖಲಾಗಿದೆ. ದರ: ₹{rate:.2f}/ಲೀ, ಮೌಲ್ಯ: ₹{amount:.2f}.",
        category="milk"
    )
    db.add(notif)

    db.commit()
    db.refresh(collection)

    resp = schemas.MilkCollectionResponse.model_validate(collection)
    resp.farmer_name = farmer.full_name
    resp.farmer_uid = farmer.farmer_uid
    resp.audits = [schemas.MilkAuditResponse.model_validate(a) for a in collection.audits]
    return resp


@router.put("/{collection_id}", response_model=schemas.MilkCollectionResponse)
def correct_milk_collection(
    collection_id: int,
    data: schemas.MilkCollectionCorrection,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Corrects a saved milk collection record with a permanent audit trail.
    Recalculates amounts using the applicable rule for that date and immediately
    syncs with the farmer's portal.
    """
    if not data.reason or not data.reason.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A specific correction reason is mandatory for audit trail compliance."
        )

    collection = db.query(models.MilkCollection).filter(
        models.MilkCollection.id == collection_id,
        models.MilkCollection.cooperative_id == admin.cooperative_id
    ).first()

    if not collection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Milk collection record not found in your cooperative."
        )

    if collection.payment_status in ("approved", "settled"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This record is part of an approved/settled payment and can no longer be corrected."
        )

    if collection.record_status == "void":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="This entry was removed. Record the milk again as a new entry instead.")

    # Resolve rule for collection date
    rule = resolve_rate_rule(db, admin.cooperative_id, collection.collection_date)

    # A field left out of the correction keeps its recorded value (it is not erased), so the price
    # cannot drift on a later correction.
    stored_fat = data.fat_percentage if data.fat_percentage is not None else collection.fat_percentage
    stored_snf = data.snf_percentage if data.snf_percentage is not None else collection.snf_percentage
    fat = stored_fat if stored_fat is not None else rule.base_fat
    snf = stored_snf if stored_snf is not None else rule.base_snf

    new_rate = compute_rate(rule, fat, snf)
    new_amount = calc_amount(data.quantity_litres, new_rate)

    # Record Audit Log
    audit = models.MilkRecordAudit(
        collection_id=collection.id,
        admin_id=admin.id,
        previous_quantity=collection.quantity_litres,
        new_quantity=data.quantity_litres,
        previous_fat=collection.fat_percentage,
        new_fat=stored_fat,
        previous_snf=collection.snf_percentage,
        new_snf=stored_snf,
        previous_rate=collection.rate_per_litre,
        new_rate=new_rate,
        previous_amount=collection.total_amount,
        new_amount=new_amount,
        reason=data.reason.strip()
    )
    db.add(audit)

    # Apply changes
    collection.quantity_litres = data.quantity_litres
    collection.fat_percentage = stored_fat
    collection.snf_percentage = stored_snf
    collection.rate_per_litre = new_rate
    collection.total_amount = new_amount
    collection.rate_rule_id = rule.id
    collection.calculation_method = rule.calculation_method
    collection.record_status = "corrected"
    collection.correction_reason = data.reason.strip()
    if data.notes:
        collection.notes = data.notes
    collection.updated_at = utcnow()

    # Create farmer notification regarding correction
    farmer = collection.farmer
    if farmer:
        session_en = collection.session.capitalize()
        session_kn = "ಬೆಳಿಗ್ಗೆ" if collection.session == "morning" else "ಸಂಜೆ"
        notif = models.Notification(
            cooperative_id=admin.cooperative_id,
            farmer_id=farmer.id,
            title="Milk Record Corrected",
            title_kn="ಹಾಲು ದಾಖಲೆ ತಿದ್ದುಪಡಿಯಾಗಿದೆ",
            message=f"Collection for {collection.collection_date} ({session_en}) updated to {data.quantity_litres:.1f}L (₹{new_amount:.2f}). Reason: {data.reason}",
            message_kn=f"{collection.collection_date} ({session_kn}) ದಾಖಲೆ {data.quantity_litres:.1f} ಲೀ (₹{new_amount:.2f}) ಗೆ ಬದಲಾಗಿದೆ. ಕಾರಣ: {data.reason}",
            category="milk"
        )
        db.add(notif)

    db.commit()
    db.refresh(collection)

    resp = schemas.MilkCollectionResponse.model_validate(collection)
    resp.farmer_name = farmer.full_name if farmer else None
    resp.farmer_uid = farmer.farmer_uid if farmer else None
    resp.audits = [schemas.MilkAuditResponse.model_validate(a) for a in collection.audits]
    return resp


@router.post("/{collection_id}/void")
def void_milk_collection(
    collection_id: int,
    data: schemas.MilkVoidRequest,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Removes a wrong entry (wrong farmer, date or session) that has not been billed yet.

    The row is kept as "void" with zero litres and zero value, and the original values stay in the
    correction audit, so nothing disappears from the trail; the farmer/date/session slot is freed for
    the correct entry. Billed or paid entries must be handled by cancelling the bill first.
    """
    collection = db.query(models.MilkCollection).filter(
        models.MilkCollection.id == collection_id,
        models.MilkCollection.cooperative_id == admin.cooperative_id
    ).first()
    if not collection:
        raise HTTPException(status_code=404, detail="Milk collection record not found in your cooperative.")
    if collection.record_status == "void":
        raise HTTPException(status_code=409, detail="This entry was already removed.")
    if collection.payment_status != "pending":
        raise HTTPException(status_code=409, detail="This entry is already billed, so it cannot be removed. Cancel the bill first.")

    reason = data.reason.strip()
    if len(reason) < 3:
        raise HTTPException(status_code=422, detail="Give a reason (at least 3 characters).")
    db.add(models.MilkRecordAudit(
        collection_id=collection.id, admin_id=admin.id,
        previous_quantity=collection.quantity_litres, new_quantity=0.0,
        previous_fat=collection.fat_percentage, new_fat=collection.fat_percentage,
        previous_snf=collection.snf_percentage, new_snf=collection.snf_percentage,
        previous_rate=collection.rate_per_litre, new_rate=collection.rate_per_litre,
        previous_amount=collection.total_amount, new_amount=0,
        reason=f"Removed: {reason}"[:255],
    ))
    litres = collection.quantity_litres
    collection.quantity_litres = 0.0
    collection.total_amount = 0
    collection.record_status = "void"
    collection.payment_status = "void"
    collection.correction_reason = f"Removed: {reason}"[:255]
    collection.updated_at = utcnow()

    if collection.farmer:
        session_en = collection.session.capitalize()
        session_kn = "ಬೆಳಿಗ್ಗೆ" if collection.session == "morning" else "ಸಂಜೆ"
        db.add(models.Notification(
            cooperative_id=admin.cooperative_id, farmer_id=collection.farmer_id, category="milk",
            title="Milk Entry Removed", title_kn="ಹಾಲು ದಾಖಲೆ ತೆಗೆದುಹಾಕಲಾಗಿದೆ",
            message=f"The {litres:.1f}L entry for {collection.collection_date} ({session_en}) was removed. Reason: {reason}",
            message_kn=f"{collection.collection_date} ({session_kn}) ರ {litres:.1f} ಲೀ ದಾಖಲೆಯನ್ನು ತೆಗೆದುಹಾಕಲಾಗಿದೆ. ಕಾರಣ: {reason}",
        ))
    db.commit()
    return {"message": f"Removed the {litres:.1f} L {collection.session} entry of {collection.collection_date}."}
