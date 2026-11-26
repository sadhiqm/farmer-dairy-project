"""Farmer-wise and day-wise collection reports (JSON + CSV). Requires a seeded DB."""
import csv
import datetime
import io
import itertools
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from decimal import Decimal

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
COOP = "KMF-MLN-108"
TODAY = datetime.date.today()
_day_offsets = itertools.count(1000)  # far-past days so other tests' records never land in our ranges


def _admin_headers():
    r = client.post("/api/auth/admin/login", json={
        "cooperative_code": COOP, "username_or_email": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _farmer_headers(uid="DS-FARM-101"):
    r = client.post("/api/auth/farmer/login", json={
        "cooperative_code": COOP, "farmer_uid_or_phone": uid, "pin": "1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _new_farmer(h, full_name, village="Report Village"):
    """A throwaway farmer so every assertion about its row is exact, even on a reused DB."""
    uid = f"RPT-{uuid.uuid4().hex[:8].upper()}"
    r = client.post("/api/farmers", headers=h, json={
        "farmer_uid": uid, "full_name": full_name, "phone": f"98{uuid.uuid4().int % 10**8:08d}",
        "village": village, "initial_pin": "5826"})
    assert r.status_code == 201, r.text
    return r.json()


def _rename_to_sort_last(h, farmer):
    # GET /api/farmers is ordered by name and some older tests index into it, so park test farmers at the end.
    r = client.put(f"/api/farmers/{farmer['id']}", headers=h, json={"full_name": f"Zz Report Test {farmer['farmer_uid']}"})
    assert r.status_code == 200, r.text


def _record(h, farmer_id, day, session, qty, fat=4.2, snf=8.6):
    r = client.post("/api/milk?allow_duplicate=true", headers=h, json={
        "farmer_id": farmer_id, "collection_date": day.isoformat(), "session": session,
        "quantity_litres": qty, "fat_percentage": fat, "snf_percentage": snf})
    assert r.status_code == 201, r.text
    return r.json()


def _range(start, end):
    return f"start_date={start.isoformat()}&end_date={end.isoformat()}"


def _money(values):
    return sum((Decimal(str(v)) for v in values), Decimal("0"))


def _csv_rows(resp):
    return list(csv.reader(io.StringIO(resp.text)))


def test_reports_require_admin():
    farmer = _farmer_headers()
    for path in ("/api/reports/farmers", "/api/reports/collections",
                 "/api/reports/export/farmers-csv", "/api/reports/export/daily-csv"):
        assert client.get(path, headers=farmer).status_code == 403, path
    client.cookies.clear()  # logins above left a session cookie in the TestClient
    for path in ("/api/reports/farmers", "/api/reports/collections",
                 "/api/reports/export/farmers-csv", "/api/reports/export/daily-csv"):
        assert client.get(path).status_code == 401, path


def test_default_range_is_current_month_and_totals_match_rows():
    h = _admin_headers()
    fr = client.get("/api/reports/farmers", headers=h)
    assert fr.status_code == 200, fr.text
    body = fr.json()
    assert body["start_date"] == TODAY.replace(day=1).isoformat() and body["end_date"] == TODAY.isoformat()

    # Seed data has collections in the last 14 days, so use that window regardless of the day of month.
    start = TODAY - datetime.timedelta(days=13)
    body = client.get(f"/api/reports/farmers?{_range(start, TODAY)}", headers=h).json()
    rows, t = body["rows"], body["totals"]
    assert rows, "seeded farmers should have collections in the last 14 days"
    assert t["farmers"] == len(rows)
    assert t["sessions"] == sum(r["sessions"] for r in rows)
    for key in ("milk_value", "paid_amount", "approved_amount", "pending_amount"):
        assert Decimal(str(t[key])) == _money(r[key] for r in rows), key
    assert Decimal(str(t["milk_value"])) == _money([t["paid_amount"], t["approved_amount"], t["pending_amount"]])
    for r in rows:
        assert Decimal(str(r["milk_value"])) == _money([r["paid_amount"], r["approved_amount"], r["pending_amount"]])
    assert abs(t["total_litres"] - sum(r["total_litres"] for r in rows)) <= 0.05 * len(rows) + 1e-9
    litres = [r["total_litres"] for r in rows]
    assert litres == sorted(litres, reverse=True)

    days_body = client.get(f"/api/reports/collections?{_range(start, TODAY)}", headers=h).json()
    days, dt = days_body["days"], days_body["totals"]
    assert [d["date"] for d in days] == sorted(d["date"] for d in days)
    assert dt["days_with_collection"] == len(days)
    assert dt["entries"] == sum(d["entries"] for d in days) == t["sessions"]
    assert Decimal(str(dt["milk_value"])) == _money(d["milk_value"] for d in days) == Decimal(str(t["milk_value"]))
    assert abs(dt["total_litres"] - t["total_litres"]) < 1e-9
    assert abs(dt["total_litres"] - (dt["morning_litres"] + dt["evening_litres"])) <= 0.1 + 1e-9
    assert dt["farmers"] == t["farmers"]
    assert abs(dt["avg_daily_litres"] - round(dt["total_litres"] / len(days), 1)) <= 0.1 + 1e-9


def test_new_record_shows_up_in_farmer_row_and_day_row():
    h = _admin_headers()
    farmer = _new_farmer(h, "Report Row Farmer")
    day = TODAY - datetime.timedelta(days=next(_day_offsets))
    q = _range(day, day)
    before = client.get(f"/api/reports/collections?{q}", headers=h).json()["days"]
    before_day = before[0] if before else {"entries": 0, "morning_litres": 0.0, "evening_litres": 0.0, "milk_value": 0.0}

    m = _record(h, farmer["id"], day, "morning", 12.5, fat=4.4, snf=8.7)
    e = _record(h, farmer["id"], day, "evening", 7.25, fat=4.0, snf=8.5)

    rows = client.get(f"/api/reports/farmers?{q}", headers=h).json()["rows"]
    row = next(r for r in rows if r["farmer_id"] == farmer["id"])
    assert row["farmer_uid"] == farmer["farmer_uid"] and row["full_name"] == "Report Row Farmer"
    assert row["village"] == "Report Village" and row["is_active"] is True
    assert row["sessions"] == 2
    assert row["total_litres"] == round(12.5 + 7.25, 1)
    assert Decimal(str(row["milk_value"])) == _money([m["total_amount"], e["total_amount"]])
    assert Decimal(str(row["pending_amount"])) == _money([m["total_amount"], e["total_amount"]])
    assert row["paid_amount"] == 0 and row["approved_amount"] == 0
    assert row["avg_fat"] == 4.2 and row["avg_snf"] == 8.6
    assert row["last_collection_date"] == day.isoformat()

    after = client.get(f"/api/reports/collections?{q}", headers=h).json()["days"]
    assert len(after) == 1 and after[0]["date"] == day.isoformat()
    d = after[0]
    assert d["entries"] - before_day["entries"] == 2
    assert abs((d["morning_litres"] - before_day["morning_litres"]) - 12.5) < 0.051
    assert abs((d["evening_litres"] - before_day["evening_litres"]) - 7.25) < 0.051
    assert Decimal(str(d["milk_value"])) - Decimal(str(before_day["milk_value"])) == _money([m["total_amount"], e["total_amount"]])
    _rename_to_sort_last(h, farmer)


def test_paid_approved_pending_split():
    h = _admin_headers()
    farmer = _new_farmer(h, "Report Split Farmer")
    d1, d2, d3 = (TODAY - datetime.timedelta(days=next(_day_offsets)) for _ in range(3))
    paid_rec = _record(h, farmer["id"], d1, "morning", 10.0)
    approved_rec = _record(h, farmer["id"], d2, "morning", 8.5)
    pending_rec = _record(h, farmer["id"], d3, "evening", 6.3)

    s1 = client.post("/api/payments/settle", headers=h, json={"farmer_id": farmer["id"], "period_start": d1.isoformat(), "period_end": d1.isoformat()})
    assert s1.status_code == 201, s1.text
    done = client.put(f"/api/payments/{s1.json()['id']}", headers=h, json={
        "status": "completed", "reference_no": "UTR123456", "payment_date": TODAY.isoformat()})
    assert done.status_code == 200, done.text
    s2 = client.post("/api/payments/settle", headers=h, json={"farmer_id": farmer["id"], "period_start": d2.isoformat(), "period_end": d2.isoformat()})
    assert s2.status_code == 201, s2.text

    start, end = min(d1, d2, d3), max(d1, d2, d3)
    body = client.get(f"/api/reports/farmers?{_range(start, end)}", headers=h).json()
    row = next(r for r in body["rows"] if r["farmer_id"] == farmer["id"])
    assert row["sessions"] == 3
    assert row["paid_amount"] == paid_rec["total_amount"]
    assert row["approved_amount"] == approved_rec["total_amount"]
    assert row["pending_amount"] == pending_rec["total_amount"]
    assert Decimal(str(row["milk_value"])) == _money([paid_rec["total_amount"], approved_rec["total_amount"], pending_rec["total_amount"]])
    assert row["last_collection_date"] == end.isoformat()
    _rename_to_sort_last(h, farmer)


def test_date_validation():
    h = _admin_headers()
    for path in ("/api/reports/farmers", "/api/reports/collections",
                 "/api/reports/export/farmers-csv", "/api/reports/export/daily-csv"):
        assert client.get(f"{path}?start_date=2026-02-01&end_date=2026-01-01", headers=h).status_code == 422, path
        assert client.get(f"{path}?start_date=2024-01-01&end_date=2025-01-01", headers=h).status_code == 422, path  # 367 days
        assert client.get(f"{path}?start_date=not-a-date", headers=h).status_code == 422, path
    # A full leap year (366 days) is allowed.
    assert client.get("/api/reports/farmers?start_date=2024-01-01&end_date=2024-12-31", headers=h).status_code == 200


def test_csv_exports_have_header_total_and_escape_formulas():
    h = _admin_headers()
    farmer = _new_farmer(h, "=HYPERLINK(\"http://evil.example\",\"click\")", village="@SUM(A1:A9)")
    day = TODAY - datetime.timedelta(days=next(_day_offsets))
    rec = _record(h, farmer["id"], day, "morning", 9.5)
    q = _range(day, day)

    fr = client.get(f"/api/reports/export/farmers-csv?{q}", headers=h)
    assert fr.status_code == 200, fr.text
    assert fr.headers["content-type"].startswith("text/csv")
    assert fr.headers["content-disposition"].startswith("attachment;") and ".csv" in fr.headers["content-disposition"]
    rows = _csv_rows(fr)
    assert rows[0][:3] == ["Farmer UID", "Farmer Name", "Village"] and "Milk Value (INR)" in rows[0]
    assert rows[-1][0] == "TOTAL"
    report = client.get(f"/api/reports/farmers?{q}", headers=h).json()
    assert len(rows) == len(report["rows"]) + 2
    mine = next(r for r in rows[1:-1] if r[0] == farmer["farmer_uid"])
    assert mine[1] == "'" + farmer["full_name"]  # formula neutralised
    assert mine[2] == "'@SUM(A1:A9)"
    value_col = rows[0].index("Milk Value (INR)")
    assert mine[value_col] == f"{rec['total_amount']:.2f}"
    assert rows[-1][value_col] == f"{report['totals']['milk_value']:.2f}"
    assert not any(cell.startswith(("=", "+", "@")) for r in rows for cell in r)

    dr = client.get(f"/api/reports/export/daily-csv?{q}", headers=h)
    assert dr.status_code == 200, dr.text
    assert dr.headers["content-type"].startswith("text/csv")
    assert "attachment;" in dr.headers["content-disposition"]
    drows = _csv_rows(dr)
    assert drows[0][0] == "Date" and "Milk Value (INR)" in drows[0]
    assert drows[1][0] == day.isoformat()
    assert drows[-1][0] == "TOTAL" and len(drows) == 3
    days_report = client.get(f"/api/reports/collections?{q}", headers=h).json()
    assert drows[-1][drows[0].index("Milk Value (INR)")] == f"{days_report['totals']['milk_value']:.2f}"

    # The raw collections export shares the same guard.
    raw = client.get(f"/api/reports/export/collections-csv?{q}", headers=h)
    assert raw.status_code == 200 and "'=HYPERLINK" in raw.text
    _rename_to_sort_last(h, farmer)
