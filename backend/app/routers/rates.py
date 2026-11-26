import datetime
import math
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_
from app.timeutil import local_today
from app.database import get_db
from app import models, schemas
from app.money import D, q2, clamp, calc_amount
from app.security import get_current_admin, get_current_user_payload

router = APIRouter(prefix="/rates", tags=["Milk Rate Management"])

def compute_rate(rule: models.MilkRateRule, fat: Optional[float] = None, snf: Optional[float] = None) -> float:
    """
    Computes milk rate per litre based on the cooperative's configured pricing rule:
    1. If calculation_method == 'flat_rate':
       Rate = rule.flat_rate or rule.base_rate (fixed per litre).
    2. If calculation_method == 'fat_snf_formula':
       Rate = base_rate + ((fat - base_fat) * 10 * fat_step) + ((snf - base_snf) * 10 * snf_step)
       Clamped between rule.min_rate and rule.max_rate.
    """
    if not rule:
        return 40.0

    calc_method = getattr(rule, "calculation_method", "fat_snf_formula") or "fat_snf_formula"

    if calc_method == "flat_rate":
        flat = rule.flat_rate if rule.flat_rate is not None else rule.base_rate
        return q2(flat)

    # Quality formula calculation (exact decimal arithmetic)
    f = D(fat if fat is not None else rule.base_fat)
    s_ = D(snf if snf is not None else rule.base_snf)

    rate = (
        D(rule.base_rate)
        + (f - D(rule.base_fat)) * 10 * D(rule.fat_rate_step)
        + (s_ - D(rule.base_snf)) * 10 * D(rule.snf_rate_step)
    )

    min_r = rule.min_rate if rule.min_rate is not None else 20.0
    max_r = rule.max_rate if rule.max_rate is not None else 80.0
    return q2(clamp(rate, min_r, max_r))


def resolve_rate_rule(db: Session, cooperative_id: int, target_date: datetime.date) -> models.MilkRateRule:
    """
    Resolves the authoritative MilkRateRule for a cooperative on a specific collection date
    using effective date windows (effective_date <= target_date <= effective_to).
    """
    # 1. Match effective date range
    rule = db.query(models.MilkRateRule).filter(
        models.MilkRateRule.cooperative_id == cooperative_id,
        models.MilkRateRule.effective_date <= target_date,
        or_(
            models.MilkRateRule.effective_to.is_(None),
            models.MilkRateRule.effective_to >= target_date
        )
    ).order_by(models.MilkRateRule.effective_date.desc(), models.MilkRateRule.id.desc()).first()

    if rule:
        return rule

    # 2. Fallback to active rule
    active_rule = db.query(models.MilkRateRule).filter(
        models.MilkRateRule.cooperative_id == cooperative_id,
        models.MilkRateRule.is_active == True
    ).order_by(models.MilkRateRule.effective_date.desc(), models.MilkRateRule.id.desc()).first()

    if active_rule:
        return active_rule

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="No milk rate rule is configured for your cooperative. An admin must create one under Rates."
    )


@router.get("/current", response_model=schemas.MilkRateRuleResponse)
def get_current_rate_rule(
    date: Optional[datetime.date] = None,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """
    Retrieves the active rate rule for the caller's cooperative.
    If a collection date is provided, resolves the rule effective on that date.
    """
    coop_id = payload.get("cooperative_id")
    target_date = date or local_today()
    rule = resolve_rate_rule(db, coop_id, target_date)
    return rule


@router.get("", response_model=List[schemas.MilkRateRuleResponse])
def get_rate_rules(
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Returns all configured rate rules for the authenticated admin's cooperative.
    """
    rules = db.query(models.MilkRateRule).filter(
        models.MilkRateRule.cooperative_id == admin.cooperative_id
    ).order_by(models.MilkRateRule.effective_date.desc()).all()
    return rules


@router.post("", response_model=schemas.MilkRateRuleResponse, status_code=status.HTTP_201_CREATED)
def create_rate_rule(
    data: schemas.MilkRateRuleCreate,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Configures a new rate rule for the cooperative.
    Supports either flat rate or quality formula with custom steps and bounds.

    Date windows never overlap: rules that started earlier end the day before this one starts; a
    rule with the same start date is replaced; and if a later rule already exists, this (backdated)
    rule ends the day before that later rule starts. Already-recorded milk keeps its price until it
    is corrected.
    """
    start = data.effective_date
    day_before = start - datetime.timedelta(days=1)
    rules = db.query(models.MilkRateRule).filter(models.MilkRateRule.cooperative_id == admin.cooperative_id).all()

    for pr in rules:
        pr_end = pr.effective_to
        if pr.effective_date < start:
            if pr_end is None or pr_end >= start:
                pr.effective_to = day_before
            pr.is_active = False
        elif pr.effective_date == start:
            # Replaced: an empty window keeps it as history (milk records may reference it).
            pr.effective_to = day_before
            pr.is_active = False

    later_starts = sorted(pr.effective_date for pr in rules if pr.effective_date > start)
    effective_to = data.effective_to
    if later_starts and (effective_to is None or effective_to >= later_starts[0]):
        effective_to = later_starts[0] - datetime.timedelta(days=1)

    new_rule = models.MilkRateRule(
        cooperative_id=admin.cooperative_id,
        rule_name=data.rule_name or "Cooperative Procurement Rule",
        version=data.version or "1.0",
        calculation_method=data.calculation_method or "fat_snf_formula",
        flat_rate=data.flat_rate if data.flat_rate is not None else 40.0,
        base_rate=data.base_rate,
        base_fat=data.base_fat,
        base_snf=data.base_snf,
        fat_rate_step=data.fat_rate_step,
        snf_rate_step=data.snf_rate_step,
        min_fat=data.min_fat,
        max_fat=data.max_fat,
        min_snf=data.min_snf,
        max_snf=data.max_snf,
        min_rate=data.min_rate,
        max_rate=data.max_rate,
        effective_date=data.effective_date,
        effective_to=effective_to,
        created_by_admin_id=admin.id,
        # Not "active" when a later rule already takes over (it only fills the gap before it).
        is_active=not later_starts
    )
    db.add(new_rule)
    db.commit()
    db.refresh(new_rule)
    return new_rule


@router.get("/calculate")
def calculate_rate_preview(
    quantity: float,
    fat: Optional[float] = 4.0,
    snf: Optional[float] = 8.5,
    collection_date: Optional[datetime.date] = None,
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db)
):
    """
    Authoritative simulation / calculation endpoint.
    Calculates rate per litre and total amount based on the cooperative's rule
    effective for the given collection date.
    """
    if not math.isfinite(quantity) or quantity <= 0 or quantity > 1000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Milk quantity must be between 0 and 1000 litres."
        )
    for label, value, low, high in (("Fat", fat, 1.0, 15.0), ("SNF", snf, 4.0, 15.0)):
        if value is not None and (not math.isfinite(value) or not low <= value <= high):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"{label} percentage must be between {low} and {high}.")

    coop_id = payload.get("cooperative_id")
    target_date = collection_date or local_today()
    rule = resolve_rate_rule(db, coop_id, target_date)

    rate = compute_rate(rule, fat, snf)
    amount = calc_amount(quantity, rate)

    return {
        "quantity_litres": round(quantity, 2),
        "fat_percentage": fat,
        "snf_percentage": snf,
        "rate_per_litre": rate,
        "total_amount": amount,
        "calculation_method": rule.calculation_method,
        "base_rate": rule.base_rate,
        "flat_rate": rule.flat_rate,
        "rule_id": rule.id,
        "rule_name": rule.rule_name,
        "rule_version": rule.version
    }
