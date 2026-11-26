import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.timeutil import local_today
from app.database import get_db
from app import models, schemas
from app.money import D, money_sum, q2
from app.security import get_current_user_payload
from app.pdf_service import generate_passbook_pdf
from app.routers.payments import NOT_VOID, settled_paid_split
from app.routers.reports import attachment_header

router = APIRouter(prefix="/passbook", tags=["Digital E-Passbook"])

MC = models.MilkCollection


def _period_records(db: Session, farmer_id: int, start_date: datetime.date, end_date: datetime.date):
    """The farmer's milk records in the period (voided entries left out), oldest first."""
    return db.query(MC).filter(
        MC.farmer_id == farmer_id,
        MC.collection_date >= start_date,
        MC.collection_date <= end_date,
        NOT_VOID,
    ).order_by(MC.collection_date.asc(), MC.session.asc()).all()


def _paid_and_deductions(db: Session, farmer_id: int, start_date: datetime.date, end_date: datetime.date):
    """(paid, deductions) for the farmer's settled milk in the period: paid is what completed bills
    actually paid (allocated pro rata when a bill straddles the period), deductions the shortfall."""
    split = settled_paid_split(db, MC.farmer_id == farmer_id, MC.collection_date >= start_date,
                               MC.collection_date <= end_date)
    return split.get(farmer_id, (0.0, 0.0))


@router.get("", response_model=schemas.PassbookSummaryResponse)
def get_passbook(
    farmer_id: Optional[int] = None,
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")

    # Determine target farmer
    target_farmer_id = payload.get("user_id") if role == "farmer" else farmer_id
    if not target_farmer_id:
        raise HTTPException(status_code=400, detail="farmer_id is required for admin.")

    farmer = db.query(models.Farmer).filter(
        models.Farmer.id == target_farmer_id,
        models.Farmer.cooperative_id == coop_id
    ).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer not found in your cooperative.")

    # Default to current month if dates not provided
    today = local_today()
    if not start_date:
        start_date = today.replace(day=1)
    if not end_date:
        end_date = today

    if start_date > end_date:
        raise HTTPException(status_code=400, detail="Start date cannot be after end date.")

    records = _period_records(db, farmer.id, start_date, end_date)

    def _aggregate(*conditions):
        """One SQL round-trip: litres, amount, avg fat/snf (voided entries excluded)."""
        row = db.query(
            func.coalesce(func.sum(MC.quantity_litres), 0.0),
            func.coalesce(func.sum(MC.total_amount), 0.0),
            func.coalesce(func.avg(MC.fat_percentage), 0.0),
            func.coalesce(func.avg(MC.snf_percentage), 0.0),
        ).filter(MC.farmer_id == farmer.id, NOT_VOID, *conditions).one()
        return [float(x) for x in row]

    total_litres, total_amount, avg_fat, avg_snf = _aggregate(
        MC.collection_date >= start_date, MC.collection_date <= end_date
    )
    # Paid = money the completed bills actually paid; a short payment's shortfall is reported as
    # deductions, so total_earnings = paid + deductions + pending to the paisa.
    paid_amount, deductions_amount = _paid_and_deductions(db, farmer.id, start_date, end_date)
    pending_amount = q2(D(q2(total_amount)) - D(paid_amount) - D(deductions_amount))

    today_litres, today_earnings, _, _ = _aggregate(MC.collection_date == today)
    month_start = today.replace(day=1)
    month_litres, month_earnings, _, _ = _aggregate(
        MC.collection_date >= month_start, MC.collection_date <= today
    )

    coop = farmer.cooperative

    record_responses = []
    for r in records:
        resp = schemas.MilkCollectionResponse.model_validate(r)
        resp.farmer_name = farmer.full_name
        resp.farmer_uid = farmer.farmer_uid
        resp.audits = [schemas.MilkAuditResponse.model_validate(a) for a in r.audits]
        record_responses.append(resp)

    return schemas.PassbookSummaryResponse(
        farmer_id=farmer.id,
        farmer_name=farmer.full_name,
        farmer_uid=farmer.farmer_uid,
        cooperative_name=coop.name if coop else "",
        cooperative_code=coop.code if coop else "",
        total_litres=round(total_litres, 1),
        avg_fat=round(avg_fat, 2),
        avg_snf=round(avg_snf, 2),
        total_earnings=q2(total_amount),
        paid_amount=paid_amount,
        deductions_amount=deductions_amount,
        pending_amount=pending_amount,
        today_litres=round(today_litres, 1),
        today_earnings=q2(today_earnings),
        month_litres=round(month_litres, 1),
        month_earnings=q2(month_earnings),
        records=record_responses
    )

@router.get("/pdf")
def download_passbook_pdf(
    farmer_id: Optional[int] = None,
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """
    Generates and downloads an authorized digital e-passbook PDF statement for the requested period.
    Strictly enforces cooperative isolation and farmer data ownership.
    Logs audit record of the statement generation (only once the PDF was built).
    """
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")

    # Security check: Farmers can only download their own passbook
    if role == "farmer":
        target_farmer_id = payload.get("user_id")
    else:
        # Admin must specify farmer_id
        if not farmer_id:
            raise HTTPException(status_code=400, detail="farmer_id is required for admin statement generation.")
        target_farmer_id = farmer_id

    farmer = db.query(models.Farmer).filter(
        models.Farmer.id == target_farmer_id,
        models.Farmer.cooperative_id == coop_id
    ).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer profile not found in your cooperative.")

    today = local_today()
    if not start_date:
        start_date = today.replace(day=1)
    if not end_date:
        end_date = today

    # Date range validation
    if start_date > end_date:
        raise HTTPException(status_code=400, detail="Start date cannot be after end date.")

    records = _period_records(db, farmer.id, start_date, end_date)
    paid_amount, deductions_amount = _paid_and_deductions(db, farmer.id, start_date, end_date)

    coop = farmer.cooperative
    reference_no = f"DS-PB-{coop.code}-{farmer.farmer_uid}-{start_date.strftime('%Y%m%d')}-{end_date.strftime('%Y%m%d')}"

    records_data = []
    for r in records:
        records_data.append({
            "collection_date": r.collection_date.isoformat(),
            "session": r.session,
            "quantity_litres": r.quantity_litres,
            "fat_percentage": r.fat_percentage,
            "snf_percentage": r.snf_percentage,
            "rate_per_litre": r.rate_per_litre,
            "total_amount": r.total_amount,
            "payment_status": r.payment_status,
            "record_status": r.record_status,
            "correction_reason": r.correction_reason
        })

    pdf_bytes = generate_passbook_pdf(
        cooperative={
            "name": coop.name,
            "code": coop.code,
            "locality": coop.locality,
            "contact_phone": coop.contact_phone,
            "address": coop.address
        },
        farmer={
            "full_name": farmer.full_name,
            "farmer_uid": farmer.farmer_uid,
            "phone": farmer.phone,
            "village": farmer.village,
            "bank_account_no": farmer.bank_account_no,
            "ifsc_code": farmer.ifsc_code
        },
        records=records_data,
        period_start=start_date.isoformat(),
        period_end=end_date.isoformat(),
        reference_no=reference_no,
        paid_amount=paid_amount,
        deductions_amount=deductions_amount,
    )
    headers = {"Content-Disposition": attachment_header(
        f"DairySathi_Passbook_{farmer.farmer_uid}_{start_date}_{end_date}.pdf")}

    # Log statement generation audit (after the statement exists, so failures leave no audit row)
    db.add(models.PassbookDownloadAudit(
        cooperative_id=coop_id,
        farmer_id=farmer.id,
        requested_by_role=role or "farmer",
        requested_by_id=payload.get("user_id") or 0,
        period_start=start_date,
        period_end=end_date,
        record_count=len(records),
        total_milk_value=money_sum(r.total_amount for r in records),
        reference_number=reference_no
    ))
    db.commit()

    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)
