import datetime
import csv
import io
import re
import unicodedata
from typing import List, Optional
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, case, distinct
from app.timeutil import local_today
from app.database import get_db
from app import models
from app.money import D, q2, money_sum
from app.routers.payments import NOT_VOID, settled_paid_split
from app.security import get_current_admin

router = APIRouter(prefix="/reports", tags=["Reports & Analytics"])

MAX_REPORT_DAYS = 366
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", chr(9), chr(13))
# Excel only reads a CSV as UTF-8 (Kannada names, the rupee sign) when it starts with a BOM.
CSV_BOM = "\ufeff"


def csv_safe(value):
    """Prevent CSV/Excel formula injection from user-controlled text (names, villages, UIDs)."""
    if isinstance(value, str) and value[:1] in _CSV_FORMULA_PREFIXES:
        return "'" + value
    return value


def attachment_header(filename: str) -> str:
    """Content-Disposition for a download whose name may contain user text (farmer UIDs, codes).

    HTTP headers are Latin-1 and a quote or backslash would end the quoted filename early, so the
    plain `filename` is reduced to safe ASCII and the exact name goes in RFC 5987 `filename*`
    (which browsers prefer)."""
    def _ascii(text: str) -> str:
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")

    stem, dot, ext = filename.rpartition(".")
    if not dot:
        stem, ext = filename, ""
    ascii_name = (_ascii(stem) or "download") + (f".{_ascii(ext)}" if _ascii(ext) else "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"


def _csv_response(header: list, rows: list, filename: str) -> Response:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    # Bytes start with the UTF-8 BOM (EF BB BF). The "utf-8-sig" label tells Python HTTP clients
    # to drop it when decoding; browsers save the attachment bytes as they are.
    return Response(
        content=(CSV_BOM + output.getvalue()).encode("utf-8"),
        media_type="text/csv; charset=utf-8-sig",
        headers={"Content-Disposition": attachment_header(filename)}
    )

@router.get("/summary")
def get_admin_dashboard_summary(
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    coop_id = admin.cooperative_id
    today = local_today()
    start_of_month = today.replace(day=1)

    total_farmers = db.query(func.count(models.Farmer.id)).filter(
        models.Farmer.cooperative_id == coop_id,
        models.Farmer.is_active == True
    ).scalar() or 0

    MC = models.MilkCollection

    def _totals(*conditions):
        row = db.query(
            func.coalesce(func.sum(MC.quantity_litres), 0.0),
            func.coalesce(func.sum(MC.total_amount), 0.0),
            func.count(MC.id),
        ).filter(MC.cooperative_id == coop_id, NOT_VOID, *conditions).one()
        return float(row[0]), float(row[1]), int(row[2])

    today_litres, today_amount, today_count = _totals(MC.collection_date == today)
    today_morning = float(db.query(func.coalesce(func.sum(MC.quantity_litres), 0.0)).filter(
        MC.cooperative_id == coop_id, NOT_VOID, MC.collection_date == today, MC.session == "morning").scalar())
    today_evening = float(db.query(func.coalesce(func.sum(MC.quantity_litres), 0.0)).filter(
        MC.cooperative_id == coop_id, NOT_VOID, MC.collection_date == today, MC.session == "evening").scalar())
    monthly_litres, monthly_amount, _ = _totals(MC.collection_date >= start_of_month)

    # Not yet paid (billed awaiting payment + not yet billed), money actually paid on completed
    # bills, and the shortfall of short-paid bills (approved - paid). Same definitions as the
    # farmer report's pending+approved / paid_amount / deductions_amount, over all dates.
    pending_payouts = db.query(func.sum(models.MilkCollection.total_amount)).filter(
        models.MilkCollection.cooperative_id == coop_id,
        models.MilkCollection.payment_status != "settled",
        NOT_VOID,
    ).scalar() or 0.0

    PS = models.PaymentSettlement
    completed_paid, completed_approved = db.query(
        func.coalesce(func.sum(PS.paid_amount), 0), func.coalesce(func.sum(PS.approved_amount), 0)
    ).filter(PS.cooperative_id == coop_id, PS.status == "completed").one()
    completed_settlements_amount = q2(completed_paid or 0)
    deductions_amount = q2(D(q2(completed_approved or 0)) - D(completed_settlements_amount))

    # Upcoming vaccinations
    upcoming_reminders = db.query(func.count(models.CattleReminder.id)).filter(
        models.CattleReminder.cooperative_id == coop_id,
        models.CattleReminder.due_date >= today,
        models.CattleReminder.due_date <= today + datetime.timedelta(days=14),
        models.CattleReminder.status == "upcoming"
    ).scalar() or 0

    return {
        "total_farmers": total_farmers,
        "today_collection": {
            "total_litres": round(today_litres, 1),
            "morning_litres": round(today_morning, 1),
            "evening_litres": round(today_evening, 1),
            "amount": q2(today_amount),
            "entries_count": today_count
        },
        "monthly_collection": {
            "total_litres": round(monthly_litres, 1),
            "total_amount": q2(monthly_amount),
            "avg_daily_litres": round(monthly_litres / max(today.day, 1), 1)
        },
        "financials": {
            "pending_amount": q2(pending_payouts),
            "completed_settlements": completed_settlements_amount,
            "deductions_amount": deductions_amount,
        },
        "upcoming_vaccinations": upcoming_reminders
    }

@router.get("/trends")
def get_collection_trends(
    days: int = Query(14, ge=1, le=366),
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    coop_id = admin.cooperative_id
    today = local_today()
    start_date = today - datetime.timedelta(days=days - 1)

    records = db.query(models.MilkCollection).filter(
        models.MilkCollection.cooperative_id == coop_id,
        models.MilkCollection.collection_date >= start_date,
        models.MilkCollection.collection_date <= today,
        NOT_VOID,
    ).all()

    daily_map = {}
    for i in range(days):
        d = start_date + datetime.timedelta(days=i)
        daily_map[d.isoformat()] = {
            "date": d.strftime("%d %b"),
            "full_date": d.isoformat(),
            "morning": 0.0,
            "evening": 0.0,
            "total": 0.0,
            "amount": 0.0
        }

    for r in records:
        d_str = r.collection_date.isoformat()
        if d_str in daily_map:
            if r.session == "morning":
                daily_map[d_str]["morning"] += r.quantity_litres
            else:
                daily_map[d_str]["evening"] += r.quantity_litres
            daily_map[d_str]["total"] += r.quantity_litres
            daily_map[d_str]["amount"] += r.total_amount

    # Round values
    trend_data = []
    for k in sorted(daily_map.keys()):
        item = daily_map[k]
        trend_data.append({
            "date": item["date"],
            "full_date": item["full_date"],
            "morning": round(item["morning"], 1),
            "evening": round(item["evening"], 1),
            "total": round(item["total"], 1),
            "amount": q2(item["amount"])
        })

    return trend_data

@router.get("/quality")
def get_quality_distribution(
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    coop_id = admin.cooperative_id
    today = local_today()
    start_date = today - datetime.timedelta(days=30)

    records = db.query(models.MilkCollection).filter(
        models.MilkCollection.cooperative_id == coop_id,
        models.MilkCollection.collection_date >= start_date,
        models.MilkCollection.fat_percentage != None,
        NOT_VOID,
    ).all()

    # Fat Buckets: < 3.5%, 3.5% - 4.0%, 4.0% - 4.5%, > 4.5%
    fat_brackets = {"Below 3.5%": 0, "3.5% - 4.0%": 0, "4.0% - 4.5%": 0, "Above 4.5%": 0}
    for r in records:
        f = r.fat_percentage
        if f < 3.5:
            fat_brackets["Below 3.5%"] += 1
        elif f <= 4.0:
            fat_brackets["3.5% - 4.0%"] += 1
        elif f <= 4.5:
            fat_brackets["4.0% - 4.5%"] += 1
        else:
            fat_brackets["Above 4.5%"] += 1

    return {
        "fat_distribution": [{"label": k, "count": v} for k, v in fat_brackets.items()],
        "sample_size": len(records)
    }

@router.get("/export/collections-csv")
def export_collections_csv(
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    coop_id = admin.cooperative_id
    today = local_today()
    if not start_date:
        start_date = today.replace(day=1)
    if not end_date:
        end_date = today

    if start_date > end_date:
        raise HTTPException(status_code=422, detail="Start date cannot be after end date.")

    records = db.query(models.MilkCollection).filter(
        models.MilkCollection.cooperative_id == coop_id,
        models.MilkCollection.collection_date >= start_date,
        models.MilkCollection.collection_date <= end_date,
        NOT_VOID,
    ).order_by(models.MilkCollection.collection_date.asc(), models.MilkCollection.session.asc()).all()

    header = [
        "Collection ID", "Date", "Session", "Farmer UID", "Farmer Name", "Village",
        "Quantity (L)", "Fat %", "SNF %", "Rate (INR/L)", "Total Amount (INR)", "Payment Status"
    ]
    rows = [[
        r.id,
        r.collection_date.isoformat(),
        r.session,
        csv_safe(r.farmer.farmer_uid) if r.farmer else "",
        csv_safe(r.farmer.full_name) if r.farmer else "",
        csv_safe(r.farmer.village) if r.farmer else "",
        r.quantity_litres,
        r.fat_percentage if r.fat_percentage is not None else "",
        r.snf_percentage if r.snf_percentage is not None else "",
        r.rate_per_litre,
        r.total_amount,
        r.payment_status
    ] for r in records]

    filename = f"Milk_Collections_{admin.cooperative.code}_{start_date}_{end_date}.csv"
    return _csv_response(header, rows, filename)


# ---------------------------------------------------------------------------------------------
# Farmer-wise and day-wise collection reports (JSON + CSV). Everything is aggregated in SQL and
# scoped to the admin's cooperative; money goes through app.money so totals reconcile to the paisa.
# ---------------------------------------------------------------------------------------------

MC = models.MilkCollection
F = models.Farmer


class FarmerReportRow(BaseModel):
    farmer_id: int
    farmer_uid: str
    full_name: str
    village: Optional[str] = None
    is_active: bool
    sessions: int
    total_litres: float
    avg_fat: Optional[float] = None
    avg_snf: Optional[float] = None
    milk_value: float
    paid_amount: float          # money actually paid (completed bills' paid amount, pro rata)
    deductions_amount: float = 0.0  # short payments: settled milk value - paid_amount
    approved_amount: float
    pending_amount: float
    last_collection_date: Optional[datetime.date] = None


class FarmerReportTotals(BaseModel):
    farmers: int
    sessions: int
    total_litres: float
    milk_value: float
    paid_amount: float
    deductions_amount: float = 0.0
    approved_amount: float
    pending_amount: float
    avg_fat: Optional[float] = None
    avg_snf: Optional[float] = None


class FarmerReportResponse(BaseModel):
    start_date: datetime.date
    end_date: datetime.date
    totals: FarmerReportTotals
    rows: List[FarmerReportRow]


class DailyCollectionRow(BaseModel):
    date: datetime.date
    entries: int
    farmers: int
    morning_litres: float
    evening_litres: float
    total_litres: float
    avg_fat: Optional[float] = None
    avg_snf: Optional[float] = None
    milk_value: float


class CollectionReportTotals(BaseModel):
    days_with_collection: int
    entries: int
    farmers: int
    total_litres: float
    morning_litres: float
    evening_litres: float
    milk_value: float
    avg_fat: Optional[float] = None
    avg_snf: Optional[float] = None
    avg_daily_litres: float


class CollectionReportResponse(BaseModel):
    start_date: datetime.date
    end_date: datetime.date
    totals: CollectionReportTotals
    days: List[DailyCollectionRow]


def _report_range(start_date: Optional[datetime.date], end_date: Optional[datetime.date]):
    """Defaults to the current month so far; rejects reversed or over-long ranges with 422."""
    end = end_date or local_today()
    start = start_date or end.replace(day=1)
    if start > end:
        raise HTTPException(status_code=422, detail="Start date cannot be after end date.")
    if (end - start).days + 1 > MAX_REPORT_DAYS:
        raise HTTPException(status_code=422, detail=f"Report period cannot be longer than {MAX_REPORT_DAYS} days.")
    return start, end


def _in_range(coop_id: int, start: datetime.date, end: datetime.date):
    """The cooperative's milk records in the period; voided entries are not part of any report."""
    return (MC.cooperative_id == coop_id, MC.collection_date >= start, MC.collection_date <= end, NOT_VOID)


def _sum(expr):
    return func.coalesce(func.sum(expr), 0)


def _litres(value) -> float:
    return round(float(value or 0.0), 1)


def _avg(value) -> Optional[float]:
    return round(float(value), 2) if value is not None else None


def _as_date(value) -> Optional[datetime.date]:
    if value is None or isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value)[:10])


def _fmt_money(value) -> str:
    return f"{q2(value):.2f}"


def _fmt_opt(value) -> str:
    return "" if value is None else f"{value:.2f}"


def build_farmer_report(db: Session, coop_id: int, start: datetime.date, end: datetime.date) -> dict:
    scope = (F.cooperative_id == coop_id, *_in_range(coop_id, start, end))
    litres = _sum(MC.quantity_litres)
    # Settled milk splits into paid (what the completed bills actually paid, allocated pro rata
    # when a bill straddles the period) and deductions (short payments); anything not yet approved
    # for payment or settled (normally "pending") is outstanding. So
    # paid + deductions + approved + pending always reconciles to the milk value.
    approved = _sum(case((MC.payment_status == "approved", MC.total_amount), else_=0))
    pending = _sum(case((MC.payment_status.in_(("settled", "approved")), 0), else_=MC.total_amount))

    result = (
        db.query(
            F.id, F.farmer_uid, F.full_name, F.village, F.is_active,
            func.count(MC.id), litres, func.avg(MC.fat_percentage), func.avg(MC.snf_percentage),
            _sum(MC.total_amount), approved, pending, func.max(MC.collection_date),
        )
        .select_from(MC)
        .join(F, F.id == MC.farmer_id)
        .filter(*scope)
        .group_by(F.id, F.farmer_uid, F.full_name, F.village, F.is_active)
        .order_by(litres.desc(), F.full_name.asc())
        .all()
    )
    paid_split = settled_paid_split(db, *_in_range(coop_id, start, end))
    rows = [{
        "farmer_id": fid, "farmer_uid": uid, "full_name": name, "village": village,
        "is_active": bool(active), "sessions": int(sessions), "total_litres": _litres(qty),
        "avg_fat": _avg(fat), "avg_snf": _avg(snf), "milk_value": q2(value),
        "paid_amount": paid_split.get(fid, (0.0, 0.0))[0],
        "deductions_amount": paid_split.get(fid, (0.0, 0.0))[1],
        "approved_amount": q2(approved_amt), "pending_amount": q2(pending_amt),
        "last_collection_date": _as_date(last),
    } for (fid, uid, name, village, active, sessions, qty, fat, snf, value,
           approved_amt, pending_amt, last) in result]

    total_qty, avg_fat, avg_snf = (
        db.query(litres, func.avg(MC.fat_percentage), func.avg(MC.snf_percentage))
        .select_from(MC).join(F, F.id == MC.farmer_id).filter(*scope).one()
    )
    totals = {
        "farmers": len(rows),
        "sessions": sum(r["sessions"] for r in rows),
        "total_litres": _litres(total_qty),
        "milk_value": money_sum(r["milk_value"] for r in rows),
        "paid_amount": money_sum(r["paid_amount"] for r in rows),
        "deductions_amount": money_sum(r["deductions_amount"] for r in rows),
        "approved_amount": money_sum(r["approved_amount"] for r in rows),
        "pending_amount": money_sum(r["pending_amount"] for r in rows),
        "avg_fat": _avg(avg_fat),
        "avg_snf": _avg(avg_snf),
    }
    return {"start_date": start, "end_date": end, "totals": totals, "rows": rows}


def build_collection_report(db: Session, coop_id: int, start: datetime.date, end: datetime.date) -> dict:
    scope = _in_range(coop_id, start, end)
    morning = _sum(case((MC.session == "morning", MC.quantity_litres), else_=0.0))
    evening = _sum(case((MC.session == "evening", MC.quantity_litres), else_=0.0))
    litres = _sum(MC.quantity_litres)
    fat, snf = func.avg(MC.fat_percentage), func.avg(MC.snf_percentage)
    farmers = func.count(distinct(MC.farmer_id))

    result = (
        db.query(MC.collection_date, func.count(MC.id), farmers, morning, evening, litres, fat, snf,
                 _sum(MC.total_amount))
        .filter(*scope)
        .group_by(MC.collection_date)
        .order_by(MC.collection_date.asc())
        .all()
    )
    days = [{
        "date": _as_date(day), "entries": int(entries), "farmers": int(farmer_count),
        "morning_litres": _litres(m), "evening_litres": _litres(e), "total_litres": _litres(t),
        "avg_fat": _avg(f), "avg_snf": _avg(s), "milk_value": q2(value),
    } for (day, entries, farmer_count, m, e, t, f, s, value) in result]

    entries, farmer_count, m, e, t, f, s = (
        db.query(func.count(MC.id), farmers, morning, evening, litres, fat, snf).filter(*scope).one()
    )
    totals = {
        "days_with_collection": len(days),
        "entries": int(entries),
        "farmers": int(farmer_count),
        "total_litres": _litres(t),
        "morning_litres": _litres(m),
        "evening_litres": _litres(e),
        "milk_value": money_sum(d["milk_value"] for d in days),
        "avg_fat": _avg(f),
        "avg_snf": _avg(s),
        # Average over the days that actually had a collection (not calendar days in the range).
        "avg_daily_litres": round(float(t or 0.0) / len(days), 1) if days else 0.0,
    }
    return {"start_date": start, "end_date": end, "totals": totals, "days": days}


@router.get("/farmers", response_model=FarmerReportResponse)
def get_farmer_report(
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Farmer-wise milk and payment summary for every farmer with collections in the period."""
    start, end = _report_range(start_date, end_date)
    return build_farmer_report(db, admin.cooperative_id, start, end)


@router.get("/collections", response_model=CollectionReportResponse)
def get_collection_report(
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Day-wise collection totals (one row per date that has collections, ascending)."""
    start, end = _report_range(start_date, end_date)
    return build_collection_report(db, admin.cooperative_id, start, end)


@router.get("/export/farmers-csv")
def export_farmer_report_csv(
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    start, end = _report_range(start_date, end_date)
    report = build_farmer_report(db, admin.cooperative_id, start, end)
    header = [
        "Farmer UID", "Farmer Name", "Village", "Status", "Sessions", "Total Litres", "Avg Fat %",
        "Avg SNF %", "Milk Value (INR)", "Paid (INR)", "Deductions / Short Payment (INR)",
        "Approved - Awaiting Payment (INR)", "Pending (INR)", "Last Collection"
    ]
    rows = [[
        csv_safe(r["farmer_uid"]), csv_safe(r["full_name"]), csv_safe(r["village"] or ""),
        "Active" if r["is_active"] else "Inactive", r["sessions"], r["total_litres"],
        _fmt_opt(r["avg_fat"]), _fmt_opt(r["avg_snf"]), _fmt_money(r["milk_value"]),
        _fmt_money(r["paid_amount"]), _fmt_money(r["deductions_amount"]),
        _fmt_money(r["approved_amount"]), _fmt_money(r["pending_amount"]),
        r["last_collection_date"].isoformat() if r["last_collection_date"] else "",
    ] for r in report["rows"]]
    t = report["totals"]
    rows.append([
        "TOTAL", f"{t['farmers']} farmers", "", "", t["sessions"], t["total_litres"],
        _fmt_opt(t["avg_fat"]), _fmt_opt(t["avg_snf"]), _fmt_money(t["milk_value"]),
        _fmt_money(t["paid_amount"]), _fmt_money(t["deductions_amount"]),
        _fmt_money(t["approved_amount"]), _fmt_money(t["pending_amount"]), "",
    ])
    return _csv_response(header, rows, f"Farmer_Report_{admin.cooperative.code}_{start}_{end}.csv")


@router.get("/export/daily-csv")
def export_daily_report_csv(
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    admin: models.AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    start, end = _report_range(start_date, end_date)
    report = build_collection_report(db, admin.cooperative_id, start, end)
    header = [
        "Date", "Entries", "Farmers", "Morning Litres", "Evening Litres", "Total Litres",
        "Avg Fat %", "Avg SNF %", "Milk Value (INR)"
    ]
    rows = [[
        d["date"].isoformat(), d["entries"], d["farmers"], d["morning_litres"], d["evening_litres"],
        d["total_litres"], _fmt_opt(d["avg_fat"]), _fmt_opt(d["avg_snf"]), _fmt_money(d["milk_value"]),
    ] for d in report["days"]]
    t = report["totals"]
    rows.append([
        "TOTAL", t["entries"], t["farmers"], t["morning_litres"], t["evening_litres"], t["total_litres"],
        _fmt_opt(t["avg_fat"]), _fmt_opt(t["avg_snf"]), _fmt_money(t["milk_value"]),
    ])
    return _csv_response(header, rows, f"Daily_Collection_Report_{admin.cooperative.code}_{start}_{end}.csv")
