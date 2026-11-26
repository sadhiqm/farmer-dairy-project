"""Money edge cases: short payments in totals, paid-amount rounding, bill periods/overlaps,
unbilled vs unpaid, CSV BOM, download filenames and long names in the PDF. Requires a seeded DB.

Every test works on its own throwaway farmer and random far-past days, so it is re-runnable on
the same database.
"""
import csv
import datetime
import io
import os
import random
import re
import sys
import uuid
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import unquote

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from app.main import app
from app import models
from app.database import SessionLocal
from app.pdf_service import generate_passbook_pdf
from app.routers import passbook as passbook_router

from test_pdf_passbook import (
    COOP_INFO, FARMER_INFO, drawing_ops, extract, layout_problems, make_records, text_width,
)

client = TestClient(app)
COOP = "KMF-MLN-108"
TODAY = datetime.date.today()  # conftest pins APP_TIMEZONE=local, so this is the server's "today"
CENT = Decimal("0.01")


def M(value) -> Decimal:
    return Decimal(str(value))


def q(value) -> Decimal:
    return M(value).quantize(CENT, rounding=ROUND_HALF_UP)


def admin_headers():
    r = client.post("/api/auth/admin/login", json={
        "cooperative_code": COOP, "username_or_email": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def new_farmer(h, uid=None, name=None):
    uid = uid or f"MNY-{uuid.uuid4().hex[:8].upper()}"
    r = client.post("/api/farmers", headers=h, json={
        "farmer_uid": uid, "full_name": name or f"Zz Money Test {uid}",  # sorts after the seeded farmers
        "phone": f"9{uuid.uuid4().int % 10**9:09d}", "village": "Money Village", "initial_pin": "5826"})
    assert r.status_code == 201, r.text
    return r.json()


def far_days(n):
    """n consecutive far-past days (ascending), fresh per call."""
    base = random.randint(1000, 20000)
    return [TODAY - datetime.timedelta(days=base - i) for i in range(n)]


def record(h, farmer_id, day, session, qty, fat=4.2, snf=8.6):
    r = client.post("/api/milk?allow_duplicate=true", headers=h, json={
        "farmer_id": farmer_id, "collection_date": day.isoformat(), "session": session,
        "quantity_litres": qty, "fat_percentage": fat, "snf_percentage": snf})
    assert r.status_code == 201, r.text
    return r.json()


def bill(h, farmer_id, start, end):
    return client.post("/api/payments/settle", headers=h, json={
        "farmer_id": farmer_id, "period_start": start.isoformat(), "period_end": end.isoformat()})


def put(h, sid, **body):
    return client.put(f"/api/payments/{sid}", headers=h, json=body)


def rng(start, end):
    return f"start_date={start.isoformat()}&end_date={end.isoformat()}"


def latest_notification(farmer_id, title):
    db = SessionLocal()
    try:
        return db.query(models.Notification).filter(
            models.Notification.farmer_id == farmer_id, models.Notification.title == title,
        ).order_by(models.Notification.id.desc()).first()
    finally:
        db.close()


# ------------------------------------------------------------------ bug 3: short payments in totals

def test_short_payment_is_paid_amount_plus_deductions_everywhere():
    h = admin_headers()
    f = new_farmer(h)
    d1, d2, d3 = far_days(3)
    r1 = record(h, f["id"], d1, "morning", 10.0)
    r2 = record(h, f["id"], d2, "morning", 7.3, fat=4.4)
    r3 = record(h, f["id"], d2, "evening", 5.1, fat=3.9)
    r4 = record(h, f["id"], d3, "morning", 6.6)  # stays unbilled
    summary_before = client.get("/api/reports/summary", headers=h).json()["financials"]

    st = bill(h, f["id"], d1, d2)
    assert st.status_code == 201, st.text
    s = st.json()
    approved = M(s["approved_amount"])
    assert approved == q(sum(M(r["total_amount"]) for r in (r1, r2, r3)))
    short = M("23.57")
    paid = approved - short
    note = "Feed advance of Rs 23.57 deducted"
    done = put(h, s["id"], status="completed", reference_no="UTR-SHORT-1", paid_amount=float(paid), note=note)
    assert done.status_code == 200, done.text
    assert M(done.json()["paid_amount"]) == paid
    assert M(done.json()["deductions_amount"]) == short

    # Passbook over the whole bill + an unbilled day: paid is the money paid, not the milk value.
    pb = client.get(f"/api/passbook?farmer_id={f['id']}&{rng(d1, d3)}", headers=h).json()
    assert M(pb["paid_amount"]) == paid
    assert M(pb["deductions_amount"]) == short
    assert M(pb["pending_amount"]) == M(r4["total_amount"])
    assert M(pb["total_earnings"]) == M(pb["paid_amount"]) + M(pb["deductions_amount"]) + M(pb["pending_amount"])

    # Only part of the bill in range: its paid amount is allocated pro rata, rounded once per bill.
    v1 = M(r1["total_amount"])
    part = client.get(f"/api/passbook?farmer_id={f['id']}&{rng(d1, d1)}", headers=h).json()
    expected_share = q(paid * v1 / approved)
    assert M(part["paid_amount"]) == expected_share
    assert M(part["deductions_amount"]) == v1 - expected_share
    assert M(part["pending_amount"]) == 0

    # Farmer report: same split, and everything reconciles to the milk value.
    rep = client.get(f"/api/reports/farmers?{rng(d1, d3)}", headers=h).json()
    row = next(r for r in rep["rows"] if r["farmer_id"] == f["id"])
    assert M(row["paid_amount"]) == paid and M(row["deductions_amount"]) == short
    assert M(row["approved_amount"]) == 0 and M(row["pending_amount"]) == M(r4["total_amount"])
    assert M(row["milk_value"]) == M(row["paid_amount"]) + M(row["deductions_amount"]) + M(row["approved_amount"]) + M(row["pending_amount"])
    t = rep["totals"]
    for key in ("paid_amount", "deductions_amount"):
        assert M(t[key]) == sum((M(r[key]) for r in rep["rows"]), Decimal("0")), key
    assert M(t["milk_value"]) == M(t["paid_amount"]) + M(t["deductions_amount"]) + M(t["approved_amount"]) + M(t["pending_amount"])

    # Farmer report CSV carries the deductions column.
    csv_resp = client.get(f"/api/reports/export/farmers-csv?{rng(d1, d3)}", headers=h)
    lines = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8-sig"))))
    header = lines[0]
    mine = next(ln for ln in lines if ln[0] == f["farmer_uid"])
    assert mine[header.index("Paid (INR)")] == f"{paid:.2f}"
    assert mine[header.index("Deductions / Short Payment (INR)")] == f"{short:.2f}"

    # PDF statement: paid and deductions match the passbook JSON, layout stays clean.
    pdf = client.get(f"/api/passbook/pdf?farmer_id={f['id']}&{rng(d1, d3)}", headers=h)
    assert pdf.status_code == 200
    texts = [r[5] for r in extract(pdf.content)]
    assert f"Paid (settled): INR {float(paid):,.2f}" in texts
    assert any(t.startswith(f"Deductions / short payment: INR {float(short):,.2f}") for t in texts)
    assert layout_problems(pdf.content) == []

    # The farmer is told about the short payment and why.
    n = latest_notification(f["id"], "Payment Settled")
    assert n is not None
    assert f"₹{paid:.2f}" in n.message and f"₹{short:.2f}" in n.message and "deducted" in n.message
    assert note in n.message and note in n.message_kn

    # Dashboard agrees: paid and deductions moved by exactly the bill's amounts, unpaid by the bill.
    summary_after = client.get("/api/reports/summary", headers=h).json()["financials"]
    assert M(summary_after["completed_settlements"]) - M(summary_before["completed_settlements"]) == paid
    assert M(summary_after["deductions_amount"]) - M(summary_before["deductions_amount"]) == short
    assert M(summary_before["pending_amount"]) - M(summary_after["pending_amount"]) == approved


def test_full_payment_has_no_deductions_and_plain_notification():
    h = admin_headers()
    f = new_farmer(h)
    (d,) = far_days(1)
    rec = record(h, f["id"], d, "morning", 9.4)
    s = bill(h, f["id"], d, d).json()
    assert put(h, s["id"], status="completed", reference_no="UTR-FULL-1").status_code == 200
    pb = client.get(f"/api/passbook?farmer_id={f['id']}&{rng(d, d)}", headers=h).json()
    assert M(pb["paid_amount"]) == M(rec["total_amount"]) and pb["deductions_amount"] == 0
    n = latest_notification(f["id"], "Payment Settled")
    assert "deducted" not in n.message
    texts = [r[5] for r in extract(client.get(f"/api/passbook/pdf?farmer_id={f['id']}&{rng(d, d)}", headers=h).content)]
    assert not any(t.startswith("Deductions") for t in texts)


# ------------------------------------------------------------------ bug 4: paid amount rounding

def test_paid_amount_is_rounded_before_it_is_validated():
    h = admin_headers()
    f = new_farmer(h)
    d1, d2, d3 = far_days(3)
    for d in (d1, d2, d3):
        record(h, f["id"], d, "morning", 8.0)
    s1 = bill(h, f["id"], d1, d1).json()
    approved = M(s1["approved_amount"])

    # 0.004 rounds to 0.00: not a payment.
    r = put(h, s1["id"], status="completed", reference_no="UTR-RND-1", paid_amount=0.004, note="rounding test")
    assert r.status_code == 422
    # approved + 0.005 rounds up past the approved amount.
    r = put(h, s1["id"], status="completed", reference_no="UTR-RND-1", paid_amount=float(approved + M("0.005")))
    assert r.status_code == 422
    # approved + 0.004 rounds to exactly the approved amount: a full payment, no note needed.
    r = put(h, s1["id"], status="completed", reference_no="UTR-RND-1", paid_amount=float(approved + M("0.004")))
    assert r.status_code == 200, r.text
    assert M(r.json()["paid_amount"]) == approved and r.json()["deductions_amount"] == 0

    # 0.005 rounds to 0.01: valid, but a short payment, so it needs a note; stored as 0.01.
    s2 = bill(h, f["id"], d2, d2).json()
    assert put(h, s2["id"], status="completed", reference_no="UTR-RND-2", paid_amount=0.005).status_code == 422
    r = put(h, s2["id"], status="completed", reference_no="UTR-RND-2", paid_amount=0.005, note="Token payment only")
    assert r.status_code == 200, r.text
    assert M(r.json()["paid_amount"]) == M("0.01")
    assert M(r.json()["deductions_amount"]) == M(s2["approved_amount"]) - M("0.01")

    # Just under the approved amount is a short payment too (no 0.005 tolerance any more).
    s3 = bill(h, f["id"], d3, d3).json()
    under = float(M(s3["approved_amount"]) - M("0.01"))
    assert put(h, s3["id"], status="completed", reference_no="UTR-RND-3", paid_amount=under).status_code == 422


# ------------------------------------------------------------------ bug 7: unbilled vs unpaid

def test_farmer_list_separates_unbilled_from_unpaid():
    h = admin_headers()
    f = new_farmer(h)
    d1, d2 = far_days(2)
    v1 = M(record(h, f["id"], d1, "morning", 11.0)["total_amount"])
    v2 = M(record(h, f["id"], d2, "evening", 4.5)["total_amount"])

    def stats():
        listed = next(x for x in client.get(f"/api/farmers?search={f['farmer_uid']}", headers=h).json()
                      if x["id"] == f["id"])
        single = client.get(f"/api/farmers/{f['id']}", headers=h).json()
        assert (listed["pending_payout"], listed["unbilled_amount"]) == (single["pending_payout"], single["unbilled_amount"])
        return M(listed["pending_payout"]), M(listed["unbilled_amount"])

    assert stats() == (v1 + v2, v1 + v2)
    s = bill(h, f["id"], d1, d1).json()
    assert stats() == (v1 + v2, v2)        # billed but unpaid is still owed, but no longer unbilled
    assert put(h, s["id"], status="completed", reference_no="UTR-UNB-1").status_code == 200
    assert stats() == (v2, v2)


# ------------------------------------------------------------------ bug 8: bill periods

def test_bill_period_rules():
    h = admin_headers()
    f = new_farmer(h)
    d1, d2, d3 = far_days(3)
    record(h, f["id"], d1, "morning", 9.0)
    record(h, f["id"], d3, "evening", 6.0)

    # Cannot end in the future.
    r = bill(h, f["id"], TODAY - datetime.timedelta(days=3), TODAY + datetime.timedelta(days=1))
    assert r.status_code == 422 and "future" in r.json()["detail"]

    # The stored period is the first..last date actually billed, not the requested range.
    r = bill(h, f["id"], d1 - datetime.timedelta(days=5), d3 + datetime.timedelta(days=5))
    assert r.status_code == 201, r.text
    first = r.json()
    assert (first["period_start"], first["period_end"]) == (d1.isoformat(), d3.isoformat())

    # Nothing left to bill -> clear 400, no empty bill.
    r = bill(h, f["id"], d1, d3)
    assert r.status_code == 400 and "No unsettled milk records" in r.json()["detail"]

    # Milk entered late inside the live bill's period cannot go on an overlapping second bill.
    record(h, f["id"], d2, "morning", 3.0)
    r = bill(h, f["id"], d2, d2)
    assert r.status_code == 409
    assert f"#{first['id']}" in r.json()["detail"] and d1.isoformat() in r.json()["detail"]

    # Cancelled bills do not count: after cancelling, the whole period can be billed again.
    assert put(h, first["id"], status="cancelled", note="Late entry for the middle day, re-billing").status_code == 200
    r = bill(h, f["id"], d1, d3)
    assert r.status_code == 201, r.text
    again = r.json()
    assert (again["period_start"], again["period_end"]) == (d1.isoformat(), d3.isoformat())
    assert M(again["approved_amount"]) > M(first["approved_amount"])


def test_bill_today_is_allowed():
    h = admin_headers()
    f = new_farmer(h)
    record(h, f["id"], TODAY, "morning", 5.0)
    r = bill(h, f["id"], TODAY, TODAY)
    assert r.status_code == 201, r.text
    assert r.json()["period_end"] == TODAY.isoformat()
    # Leave nothing open on a seeded-looking date for later tests.
    assert put(h, r.json()["id"], status="cancelled", note="test cleanup, not a real bill").status_code == 200


# ------------------------------------------------------------------ bug 5: download filename + audit

def _audit_count(farmer_id):
    db = SessionLocal()
    try:
        return db.query(models.PassbookDownloadAudit).filter(models.PassbookDownloadAudit.farmer_id == farmer_id).count()
    finally:
        db.close()


def test_pdf_download_filename_is_header_safe_for_any_uid(monkeypatch):
    h = admin_headers()
    uid = f'DS-ಕನ್ನಡ-"Q"\\{uuid.uuid4().hex[:6].upper()}'
    f = new_farmer(h, uid=uid)
    assert f["farmer_uid"] == uid.upper()
    (d,) = far_days(1)
    record(h, f["id"], d, "morning", 7.0)

    before = _audit_count(f["id"])
    r = client.get(f"/api/passbook/pdf?farmer_id={f['id']}&{rng(d, d)}", headers=h)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    cd = r.headers["content-disposition"]
    assert cd.isascii() and cd.startswith("attachment;")
    plain = re.search(r'filename="([^"]*)"', cd).group(1)
    assert plain.endswith(".pdf") and "\\" not in plain and "Q" in plain
    exact = unquote(cd.split("filename*=UTF-8''", 1)[1])
    assert exact == f"DairySathi_Passbook_{f['farmer_uid']}_{d}_{d}.pdf"
    assert _audit_count(f["id"]) == before + 1

    # A failed statement leaves no audit row behind.
    def broken(*args, **kwargs):
        raise RuntimeError("simulated PDF failure")

    monkeypatch.setattr(passbook_router, "generate_passbook_pdf", broken)
    failing = TestClient(app, raise_server_exceptions=False)
    assert failing.get(f"/api/passbook/pdf?farmer_id={f['id']}&{rng(d, d)}", headers=h).status_code == 500
    assert _audit_count(f["id"]) == before + 1


# ------------------------------------------------------------------ bug 6: CSV BOM

def test_csv_exports_start_with_utf8_bom_for_excel():
    h = admin_headers()
    name = "Zz Money Test ಕನ್ನಡ ರೈತ"
    f = new_farmer(h, name=name)
    (d,) = far_days(1)
    record(h, f["id"], d, "morning", 8.8)
    for path, first_cell in (("collections-csv", "Collection ID"), ("farmers-csv", "Farmer UID"), ("daily-csv", "Date")):
        r = client.get(f"/api/reports/export/{path}?{rng(d, d)}", headers=h)
        assert r.status_code == 200, path
        assert r.content.startswith(b"\xef\xbb\xbf"), path
        text = r.content.decode("utf-8-sig")
        assert text.split(",", 1)[0] == first_cell, path
        assert r.text.split(",", 1)[0] == first_cell, path  # Python clients drop the BOM when decoding
        assert r.headers["content-disposition"].isascii(), path
        if path != "daily-csv":
            assert name in text, path


# ------------------------------------------------------------------ bug 9: long names in the PDF

def _name_lines(pdf_bytes):
    """Page-1 runs in the farmer card's left column above the UID line."""
    runs = [r for r in extract(pdf_bytes) if r[0] == 1 and r[3] == 48 and 655 < r[4] < 710]
    uid_y = next(r[4] for r in runs if r[5].startswith("Farmer UID:"))
    return [r for r in runs if r[4] > uid_y], runs


def test_very_long_farmer_names_wrap_without_truncation_or_overlap():
    words = "Chikkamagaluru Ramakrishnaiah Venkatasubramanya Gowda Hosahalli Siddalingappa".split()
    lower = " ".join((words * 3))[:150].strip()
    upper = lower.upper()
    one_word = "W" * 150
    for name in (lower, upper, one_word):
        farmer = {**FARMER_INFO, "full_name": name}
        for recs in (make_records(3), make_records(40)):
            pdf = generate_passbook_pdf(COOP_INFO, farmer, recs, "2026-01-01", "2026-01-31")
            assert layout_problems(pdf) == [], (name[:20], layout_problems(pdf)[:3])
            name_runs, card = _name_lines(pdf)
            joined = "".join(r[5] for r in name_runs).replace(" ", "")
            assert joined == f"Farmer Name: {name}".replace(" ", ""), name[:20]
            assert not any("..." in r[5] for r in name_runs)
            assert all(48 + text_width(r[5], r[2], r[1]) <= 320 for r in name_runs)  # left column only
            assert min(r[4] for r in card) >= 659             # village line still inside the card
            assert any(r[5] == "Farmer UID: DS-FARM-101" for r in card)


def test_two_line_names_keep_the_original_layout():
    farmer = {**FARMER_INFO, "full_name": "Chikkamagaluru Ramakrishnaiah Venkatasubramanya Gowda"}
    pdf = generate_passbook_pdf(COOP_INFO, farmer, make_records(3), "2026-01-01", "2026-01-31")
    name_runs, card = _name_lines(pdf)
    assert [r[4] for r in name_runs] == [697, 687] and all(r[2] == 8.5 for r in name_runs)
    assert next(r[4] for r in card if r[5].startswith("Farmer UID:")) == 676


# ------------------------------------------------------------------ PDF deductions row + pagination

def test_pdf_deductions_row_fits_the_pagination():
    for n in (0, 1, 21, 22, 23, 30, 31, 32, 64, 65, 66):
        recs = make_records(n)
        settled = sum((M(r["total_amount"]) for r in recs if r["payment_status"] == "settled"), Decimal("0"))
        short = min(settled, M("12.34"))
        pdf = generate_passbook_pdf(COOP_INFO, FARMER_INFO, recs, "2026-01-01", "2026-01-31",
                                    paid_amount=float(settled - short), deductions_amount=float(short))
        assert layout_problems(pdf) == [], (n, layout_problems(pdf)[:3])
        texts = {}
        for page, kind, data in drawing_ops(pdf):
            if kind == "text":
                texts.setdefault(page, []).append(data[4])
        last = max(texts)
        assert any(t == f"Page {last} of {last}" or t.startswith(f"Page {last} of {last} ") for t in texts[last])
        if short:
            pages_with_row = [p for p, ts in texts.items() if any(t.startswith("Deductions / short payment") for t in ts)]
            assert pages_with_row == [last], n
            assert f"Paid (settled): INR {float(settled - short):,.2f}" in texts[last]
        assert sum(1 for ts in texts.values() for t in ts if t in ("Morning", "Evening")) == n
