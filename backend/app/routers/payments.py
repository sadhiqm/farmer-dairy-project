import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from app.timeutil import local_today
from app.database import get_db
from app import models, schemas
from app.money import D, money_sum, q2
from app.security import get_current_admin, get_current_user_payload

router = APIRouter(prefix="/payments", tags=["Payments & Settlements"])

# ---------------------------------------------------------------------------------------------
# Settlement status workflow
#
#   approved  ("Pending payment") --> completed | on_hold | failed | cancelled
#   on_hold                        --> approved (resume) | completed | cancelled
#   failed                         --> approved (retry)  | completed | cancelled
#   completed ("Paid / Settled")   --> final
#   cancelled                      --> final (its milk records are released for re-billing)
# ---------------------------------------------------------------------------------------------
SETTLEMENT_TRANSITIONS = {
    "approved": ["completed", "on_hold", "failed", "cancelled"],
    "on_hold": ["approved", "completed", "cancelled"],
    "failed": ["approved", "completed", "cancelled"],
    "completed": [],
    "cancelled": [],
}
REASON_REQUIRED = {"on_hold", "failed", "cancelled"}
STATUS_LABELS = {
    "approved": "Pending payment",
    "on_hold": "On hold",
    "failed": "Payment failed",
    "completed": "Paid",
    "cancelled": "Cancelled",
}
# Bills that still own their milk records (a cancelled bill released them).
LIVE_BILL_STATUSES = ("approved", "on_hold", "failed", "completed")

MC = models.MilkCollection
PS = models.PaymentSettlement

# Voided ("removed") milk records stay in the table with record_status 'void' and zero amounts;
# ledgers, statements and reports leave them out. NULL-safe for rows created before the column.
NOT_VOID = func.coalesce(MC.record_status, "recorded") != "void"


def _mask_account(account_no: Optional[str]) -> Optional[str]:
    if not account_no:
        return None
    digits = account_no.strip()
    return digits[-4:] if len(digits) >= 4 else digits


def _deductions(s: models.PaymentSettlement) -> float:
    """Approved minus paid on a completed bill (a short payment); 0 for every other status."""
    if s.status != "completed":
        return 0.0
    return q2(D(s.approved_amount or 0) - D(s.paid_amount or 0))


def _to_response(s: models.PaymentSettlement) -> schemas.PaymentSettlementResponse:
    resp = schemas.PaymentSettlementResponse.model_validate(s)
    resp.farmer_name = s.farmer.full_name if s.farmer else None
    resp.farmer_uid = s.farmer.farmer_uid if s.farmer else None
    resp.farmer_bank_last4 = _mask_account(s.farmer.bank_account_no) if s.farmer else None
    resp.farmer_ifsc = s.farmer.ifsc_code if s.farmer else None
    resp.allowed_transitions = SETTLEMENT_TRANSITIONS.get(s.status, [])
    resp.deductions_amount = _deductions(s)
    resp.history = [
        schemas.SettlementHistoryResponse(
            id=h.id, from_status=h.from_status, to_status=h.to_status, note=h.note,
            admin_name=h.admin.full_name if h.admin else None, changed_at=h.changed_at,
        )
        for h in s.history
    ]
    return resp


def _notify(db: Session, s: models.PaymentSettlement, title: str, title_kn: str, message: str, message_kn: str):
    db.add(models.Notification(
        cooperative_id=s.cooperative_id, farmer_id=s.farmer_id,
        title=title, title_kn=title_kn, message=message, message_kn=message_kn, category="payment",
    ))


def _find(db: Session, settlement_id: int, payload: dict) -> models.PaymentSettlement:
    query = db.query(models.PaymentSettlement).filter(
        models.PaymentSettlement.id == settlement_id,
        models.PaymentSettlement.cooperative_id == payload.get("cooperative_id"),
    )
    if payload.get("role") == "farmer":
        query = query.filter(models.PaymentSettlement.farmer_id == payload.get("user_id"))
    settlement = query.first()
    if not settlement:
        raise HTTPException(status_code=404, detail="Settlement not found.")
    return settlement


def _overlapping_bill(db: Session, cooperative_id: int, farmer_id: int,
                      start: datetime.date, end: datetime.date) -> Optional[models.PaymentSettlement]:
    """A live (not cancelled) bill of this farmer whose period overlaps start..end, if any."""
    return db.query(PS).filter(
        PS.cooperative_id == cooperative_id,
        PS.farmer_id == farmer_id,
        PS.status.in_(LIVE_BILL_STATUSES),
        PS.period_start <= end,
        PS.period_end >= start,
    ).order_by(PS.period_start.asc(), PS.id.asc()).first()


def settled_paid_split(db: Session, *record_conditions) -> Dict[int, Tuple[float, float]]:
    """Money actually paid for the *settled* milk records matching `record_conditions`, per farmer:
    {farmer_id: (paid, deductions)}.

    Paid comes from the completed bills' `paid_amount` (not the records' milk value, which would
    hide short payments). When the conditions (e.g. a date range) cover only part of a bill, the
    bill's paid amount is allocated to the matching records in proportion to their milk value,
    once per bill and rounded half-up to paise, so a bill wholly inside the range contributes
    exactly its paid_amount. deductions = settled milk value - paid (a short payment's shortfall).
    Settled records not linked to a completed bill (legacy data) count as paid in full.
    Callers pass conditions on MilkCollection columns only.
    """
    settled = (MC.payment_status == "settled", NOT_VOID, *record_conditions)
    parts = (
        db.query(MC.farmer_id, MC.settlement_id, func.sum(MC.total_amount))
        .filter(*settled)
        .group_by(MC.farmer_id, MC.settlement_id)
        .all()
    )
    if not parts:
        return {}

    # Bills touched by the matching records, and the full milk value of each bill (all its
    # records, inside the range or not), via subqueries so long ranges never build huge IN lists.
    touched = select(MC.settlement_id).where(*settled, MC.settlement_id.isnot(None)).distinct().correlate(None)
    bills = {bid: (st, paid) for bid, st, paid in db.query(PS.id, PS.status, PS.paid_amount).filter(PS.id.in_(touched))}
    bill_values = dict(
        db.query(MC.settlement_id, func.sum(MC.total_amount))
        .filter(MC.settlement_id.in_(touched))
        .group_by(MC.settlement_id)
        .all()
    )

    totals: Dict[int, List[Decimal]] = {}
    for farmer_id, settlement_id, value in parts:
        in_range = D(q2(value or 0))
        bill = bills.get(settlement_id)
        full = D(q2(bill_values.get(settlement_id) or 0))
        if bill and bill[0] == "completed":
            paid = D(q2(D(q2(bill[1] or 0)) * in_range / full)) if full > 0 else Decimal("0")
        else:
            paid = in_range
        acc = totals.setdefault(farmer_id, [Decimal("0"), Decimal("0")])
        acc[0] += paid
        acc[1] += in_range - paid
    return {fid: (q2(paid), q2(short)) for fid, (paid, short) in totals.items()}


@router.get("", response_model=List[schemas.PaymentSettlementResponse])
def get_settlements(
    farmer_id: Optional[int] = None,
    status: Optional[str] = None,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    coop_id = payload.get("cooperative_id")
    role = payload.get("role")

    query = db.query(models.PaymentSettlement).filter(models.PaymentSettlement.cooperative_id == coop_id)

    if role == "farmer":
        query = query.filter(models.PaymentSettlement.farmer_id == payload.get("user_id"))
    elif farmer_id:
        query = query.filter(models.PaymentSettlement.farmer_id == farmer_id)

    if status:
        query = query.filter(models.PaymentSettlement.status == status)

    settlements = query.order_by(models.PaymentSettlement.created_at.desc(), models.PaymentSettlement.id.desc()).all()
    return [_to_response(s) for s in settlements]


@router.get("/{settlement_id}", response_model=schemas.PaymentSettlementResponse)
def get_settlement(
    settlement_id: int,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """One settlement with its full status history (farmers: their own only)."""
    return _to_response(_find(db, settlement_id, payload))


@router.post("/settle", response_model=schemas.PaymentSettlementResponse, status_code=status.HTTP_201_CREATED)
def create_settlement(
    data: schemas.SettlementCreate,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Computes and creates a payment settlement (bill) for a farmer over a date range.

    Bills every not-yet-billed ('pending') milk record of the farmer in the range and marks them
    'approved'. The bill's period is the first..last date of the records actually billed. The
    period may not end in the future, and may not overlap another live (not cancelled) bill of
    the same farmer. Claiming the records is atomic: if another request billed any of them in the
    meantime, nothing is created and 409 is returned.
    """
    farmer = db.query(models.Farmer).filter(
        models.Farmer.id == data.farmer_id,
        models.Farmer.cooperative_id == admin.cooperative_id
    ).first()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer not found.")

    if data.period_start > data.period_end:
        raise HTTPException(status_code=422, detail="Period start cannot be after period end.")
    today = local_today()
    if data.period_end > today:
        raise HTTPException(status_code=422, detail=f"Bill period cannot end in the future (today is {today}).")

    # Pending (not yet billed) collections in range
    collections = db.query(MC).filter(
        MC.cooperative_id == admin.cooperative_id,
        MC.farmer_id == farmer.id,
        MC.collection_date >= data.period_start,
        MC.collection_date <= data.period_end,
        MC.payment_status == "pending"
    ).all()

    if not collections:
        raise HTTPException(status_code=400, detail="No unsettled milk records found for the selected date range.")

    bill_start = min(c.collection_date for c in collections)
    bill_end = max(c.collection_date for c in collections)
    clash = _overlapping_bill(db, admin.cooperative_id, farmer.id, bill_start, bill_end)
    if clash:
        hint = "" if clash.status == "completed" else " or cancel that bill first"
        raise HTTPException(
            status_code=409,
            detail=(f"The unbilled milk in this range ({bill_start} to {bill_end}) overlaps bill #{clash.id} "
                    f"({clash.period_start} to {clash.period_end}, {STATUS_LABELS.get(clash.status, clash.status)}). "
                    f"Choose dates outside that bill{hint}."),
        )

    settlement = models.PaymentSettlement(
        cooperative_id=admin.cooperative_id,
        farmer_id=farmer.id,
        period_start=bill_start,
        period_end=bill_end,
        total_litres=0.0,
        calculated_amount=0.0,
        approved_amount=0.0,
        paid_amount=0.0,
        payment_mode=data.payment_mode,
        reference_no=data.reference_no,
        status="approved"
    )
    db.add(settlement)
    db.flush()

    # Atomic claim: only records that are still unbilled are linked. A concurrent "Generate bill"
    # for the same milk either claimed them first (rowcount short -> 409 here) or blocks on the
    # row locks (PostgreSQL) / write lock (SQLite) until ours commits and then claims nothing.
    ids = [c.id for c in collections]
    claimed = db.execute(
        update(MC)
        .where(MC.id.in_(ids), MC.payment_status == "pending")
        .values(payment_status="approved", settlement_id=settlement.id)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != len(ids):
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Some of these milk records were just billed by someone else. Refresh and try again.",
        )

    # Totals from the rows as claimed (not as first read), so a correction that committed in
    # between is billed at its corrected value.
    billed = db.query(MC.quantity_litres, MC.total_amount).filter(MC.settlement_id == settlement.id).all()
    calculated_amount = money_sum(amount for _, amount in billed)
    settlement.total_litres = round(sum(qty for qty, _ in billed), 1)
    settlement.calculated_amount = calculated_amount
    settlement.approved_amount = calculated_amount

    db.add(models.SettlementStatusHistory(
        settlement_id=settlement.id, from_status=None, to_status="approved", admin_id=admin.id,
        note=f"Bill generated for {bill_start} to {bill_end} ({len(ids)} collections)",
    ))
    _notify(
        db, settlement,
        "Payment Approved", "ಪಾವತಿ ಅನುಮೋದಿಸಲಾಗಿದೆ",
        f"Milk bill for {bill_start} to {bill_end} (₹{calculated_amount:.2f}) has been approved.",
        f"{bill_start} ರಿಂದ {bill_end} ರ ಹಾಲಿನ ಬಿಲ್ ₹{calculated_amount:.2f} ಅನುಮೋದನೆಯಾಗಿದೆ.",
    )

    db.commit()
    db.refresh(settlement)
    return _to_response(settlement)


def _bill_changed_conflict(db: Session):
    db.rollback()
    raise HTTPException(status_code=409, detail="This bill was changed by someone else. Refresh and try again.")


@router.put("/{settlement_id}", response_model=schemas.PaymentSettlementResponse)
def update_settlement_status(
    settlement_id: int,
    data: schemas.SettlementUpdate,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Moves a settlement through the payment workflow (see SETTLEMENT_TRANSITIONS).

    - completed: needs payment mode + bank reference (not for cash), payment date (not in the
      future) and paid amount (defaults to the approved amount; rounded to paise, more than 0 and
      at most the approved amount; a short payment needs a note). Linked milk records become 'settled'.
    - on_hold / failed: need a reason. Linked records stay 'approved' (still billed).
    - cancelled: needs a reason. Linked records go back to 'pending' and are unlinked, so they can
      be included in a new bill.
    - approved: resumes a held or failed payment.
    Every change is written to the settlement's status history and notified to the farmer.
    The change only applies if the bill is still in the status it was read in (optimistic
    locking); if another admin changed it meanwhile, nothing is written and 409 is returned.
    """
    settlement = _find(db, settlement_id, {"cooperative_id": admin.cooperative_id, "role": "admin"})
    current, target = settlement.status, data.status
    note = (data.note or "").strip() or None

    if target == current:
        raise HTTPException(status_code=409, detail=f"Settlement is already '{STATUS_LABELS.get(current, current)}'.")
    allowed = SETTLEMENT_TRANSITIONS.get(current, [])
    if target not in allowed:
        if not allowed:
            raise HTTPException(status_code=409, detail=f"Settlement is {STATUS_LABELS.get(current, current).lower()} and can no longer be changed.")
        raise HTTPException(
            status_code=409,
            detail=f"Cannot move a settlement from '{STATUS_LABELS.get(current, current)}' to '{STATUS_LABELS.get(target, target)}'.",
        )
    if target in REASON_REQUIRED and (not note or len(note) < 5):
        raise HTTPException(status_code=422, detail=f"Please give a reason (at least 5 characters) for '{STATUS_LABELS[target]}'.")

    approved = D(q2(settlement.approved_amount or 0))
    amount_txt = f"₹{approved:.2f}"
    period_txt = f"{settlement.period_start} to {settlement.period_end}"
    values = {"status": target, "status_note": note}

    if target == "completed":
        mode = (data.payment_mode or settlement.payment_mode or "").strip()
        if not mode:
            raise HTTPException(status_code=422, detail="Payment mode is required.")
        reference = (data.reference_no or "").strip()
        if "cash" not in mode.lower() and len(reference) < 4:
            raise HTTPException(status_code=422, detail="Enter the bank transaction / UTR reference number for this payment.")
        pay_date = data.payment_date or local_today()
        if pay_date > local_today():
            raise HTTPException(status_code=422, detail="Payment date cannot be in the future.")
        if pay_date < settlement.period_start:
            raise HTTPException(status_code=422, detail="Payment date cannot be before the billing period starts.")
        # Round to paise first, then validate the value that will actually be stored.
        paid = D(q2(data.paid_amount if data.paid_amount is not None else approved))
        if paid <= 0:
            raise HTTPException(status_code=422, detail="Paid amount must be at least ₹0.01.")
        if paid > approved:
            raise HTTPException(status_code=422, detail=f"Paid amount cannot exceed the approved amount ({amount_txt}).")
        if paid < approved and not note:
            raise HTTPException(status_code=422, detail="Paid amount is less than the approved amount: add a note explaining the short payment.")
        values.update(
            payment_mode=mode,
            reference_no=reference or settlement.reference_no,
            payment_date=pay_date,
            paid_amount=float(paid),
        )

    # Optimistic lock: apply the transition only if nobody changed the bill since we read it.
    moved = db.execute(
        update(PS)
        .where(PS.id == settlement.id, PS.status == current)
        .values(**values)
        .execution_options(synchronize_session=False)
    ).rowcount
    if moved != 1:
        _bill_changed_conflict(db)

    # Records still linked to (and billed by) this bill.
    linked = (
        update(MC)
        .where(MC.settlement_id == settlement.id, MC.cooperative_id == admin.cooperative_id,
               MC.payment_status == "approved")
        .execution_options(synchronize_session=False)
    )

    if target == "completed":
        db.execute(linked.values(payment_status="settled"))
        ref_txt = values["reference_no"] or "Cash"
        paid_txt = f"₹{paid:.2f}"
        msg = f"{paid_txt} paid via {mode} (Ref: {ref_txt}) for {period_txt}."
        msg_kn = f"{period_txt} ಅವಧಿಗೆ {paid_txt} ಮೊತ್ತವು {mode} ಮೂಲಕ ಜಮೆಯಾಗಿದೆ (ಉಲ್ಲೇಖ: {ref_txt})."
        if paid < approved:
            short_txt = f"₹{approved - paid:.2f}"
            msg += f" Bill amount was {amount_txt}; {short_txt} was deducted: {note}."
            msg_kn += f" ಬಿಲ್ ಮೊತ್ತ {amount_txt}; {short_txt} ಕಡಿತಗೊಳಿಸಲಾಗಿದೆ: {note}."
        msg += " Check your bank account."
        _notify(db, settlement, "Payment Settled", "ಪಾವತಿ ಜಮೆಯಾಗಿದೆ", msg, msg_kn)
    elif target == "on_hold":
        _notify(
            db, settlement, "Payment On Hold", "ಪಾವತಿ ತಡೆಹಿಡಿಯಲಾಗಿದೆ",
            f"Your payment of {amount_txt} for {period_txt} is on hold: {note}",
            f"{period_txt} ಅವಧಿಯ {amount_txt} ಪಾವತಿಯನ್ನು ತಡೆಹಿಡಿಯಲಾಗಿದೆ: {note}",
        )
    elif target == "failed":
        _notify(
            db, settlement, "Payment Failed", "ಪಾವತಿ ವಿಫಲವಾಗಿದೆ",
            f"Payment of {amount_txt} for {period_txt} could not be completed: {note}. The cooperative will retry.",
            f"{period_txt} ಅವಧಿಯ {amount_txt} ಪಾವತಿ ವಿಫಲವಾಗಿದೆ: {note}. ಸಹಕಾರ ಸಂಘವು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸುತ್ತದೆ.",
        )
    elif target == "cancelled":
        db.execute(linked.values(payment_status="pending", settlement_id=None))
        _notify(
            db, settlement, "Milk Bill Cancelled", "ಹಾಲಿನ ಬಿಲ್ ರದ್ದುಗೊಂಡಿದೆ",
            f"The milk bill for {period_txt} ({amount_txt}) was cancelled: {note}. These collections will be included in your next bill.",
            f"{period_txt} ಅವಧಿಯ ಹಾಲಿನ ಬಿಲ್ ({amount_txt}) ರದ್ದುಗೊಂಡಿದೆ: {note}. ಈ ಸಂಗ್ರಹಗಳು ಮುಂದಿನ ಬಿಲ್‌ನಲ್ಲಿ ಸೇರುತ್ತವೆ.",
        )
    elif target == "approved":
        _notify(
            db, settlement, "Payment Resumed", "ಪಾವತಿ ಮುಂದುವರಿದಿದೆ",
            f"Your payment of {amount_txt} for {period_txt} is being processed again.",
            f"{period_txt} ಅವಧಿಯ {amount_txt} ಪಾವತಿ ಮತ್ತೆ ಪ್ರಕ್ರಿಯೆಯಲ್ಲಿದೆ.",
        )

    db.add(models.SettlementStatusHistory(
        settlement_id=settlement.id, from_status=current, to_status=target, note=note, admin_id=admin.id,
    ))
    db.commit()
    db.refresh(settlement)
    return _to_response(settlement)
