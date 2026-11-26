import io
from app.money import D, money_sum, q2
from app.timeutil import local_now
import datetime
from typing import List, Dict, Any, Optional

class SimplePDFBuilder:
    """
    Pure Python standards-compliant PDF 1.4 document generator.
    Produces valid, printable, styled multi-page PDFs with text, tables, borders, and running footers.
    Zero external binary dependencies.
    """
    def __init__(self, page_width=595, page_height=842): # A4 in points
        self.width = page_width
        self.height = page_height
        self.page_streams = [] # list of lists of command strings
        self.current_stream = []

    def draw_rect(self, x, y, w, h, fill_rgb=None, stroke_rgb=None, line_width=1):
        cmds = []
        if stroke_rgb:
            r, g, b = stroke_rgb
            cmds.append(f"{r:.2f} {g:.2f} {b:.2f} RG")
            cmds.append(f"{line_width} w")
        if fill_rgb:
            r, g, b = fill_rgb
            cmds.append(f"{r:.2f} {g:.2f} {b:.2f} rg")
            cmds.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re B" if stroke_rgb else f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re f")
        elif stroke_rgb:
            cmds.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re S")
        self.current_stream.append(" ".join(cmds))

    def draw_text(self, text: str, x: float, y: float, font="F1", size=10, rgb=(0.14, 0.20, 0.16)):
        r, g, b = rgb
        clean_text = (
            str(text)
            .replace('\\', '\\\\')
            .replace('(', '\\(')
            .replace(')', '\\)')
            .replace('₹', 'INR ') # WinAnsi standard font replacement for currency symbol
        )
        cmd = f"BT /{font} {size} Tf {r:.2f} {g:.2f} {b:.2f} rg {x:.2f} {y:.2f} Td ({clean_text}) Tj ET"
        self.current_stream.append(cmd)

    def draw_line(self, x1, y1, x2, y2, rgb=(0.8, 0.8, 0.8), width=1):
        r, g, b = rgb
        cmd = f"{width} w {r:.2f} {g:.2f} {b:.2f} RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S"
        self.current_stream.append(cmd)

    def finish_page(self):
        if self.current_stream:
            self.page_streams.append("\n".join(self.current_stream))
            self.current_stream = []

    def build(self) -> bytes:
        if self.current_stream or not self.page_streams:
            self.finish_page()

        total_pages = len(self.page_streams)

        # Standard objects:
        # Obj 1: Catalog
        # Obj 2: Pages tree
        # Obj 3: Font F1 (Helvetica)
        # Obj 4: Font F2 (Helvetica-Bold)
        # For each page p (0 to total_pages - 1):
        #   stream obj: 4 + p*2 + 1
        #   page obj:   4 + p*2 + 2

        catalog_obj = "<< /Type /Catalog /Pages 2 0 R >>"
        page_obj_nums = [4 + p * 2 + 2 for p in range(total_pages)]
        pages_list_str = " ".join([f"{num} 0 R" for num in page_obj_nums])
        pages_obj = f"<< /Type /Pages /Kids [{pages_list_str}] /Count {total_pages} >>"
        font_regular = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        font_bold = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"

        all_objs = [catalog_obj, pages_obj, font_regular, font_bold]

        for p, stream_content in enumerate(self.page_streams):
            stream_obj_num = 4 + p * 2 + 1
            page_obj_num = 4 + p * 2 + 2
            stream_len = len(stream_content.encode('latin-1', 'replace'))
            stream_str = f"<< /Length {stream_len} >>\nstream\n{stream_content}\nendstream"
            page_str = (
                f"<< /Type /Page /Parent 2 0 R "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                f"/MediaBox [0 0 {self.width} {self.height}] "
                f"/Contents {stream_obj_num} 0 R >>"
            )
            all_objs.append(stream_str)
            all_objs.append(page_str)

        out = io.BytesIO()
        out.write(b"%PDF-1.4\n")
        offsets = []
        for i, obj_content in enumerate(all_objs, start=1):
            offsets.append(out.tell())
            out.write(f"{i} 0 obj\n{obj_content}\nendobj\n".encode('latin-1', 'replace'))

        xref_pos = out.tell()
        out.write(f"xref\n0 {len(all_objs) + 1}\n0000000000 65535 f \n".encode('latin-1'))
        for off in offsets:
            out.write(f"{off:010d} 00000 n \n".encode('latin-1'))

        trailer = f"trailer\n<< /Size {len(all_objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
        out.write(trailer.encode('latin-1'))
        return out.getvalue()


# Approximate Helvetica / Helvetica-Bold advance widths (1/1000 em) for fitting text into columns.
_W_NARROW = set("ijl.,:;'|!I ")
_W_MID = set("frt()-/[]{}*\"")
_W_WIDE = set("mwMW%@")


def text_width(text: str, size: float, font: str = "F1") -> float:
    units = 0
    for ch in str(text):
        if ch in _W_NARROW:
            units += 278
        elif ch in _W_MID:
            units += 333
        elif ch in _W_WIDE:
            units += 889
        elif ch.isupper():
            units += 722
        else:
            units += 556
    if font == "F2":
        units *= 1.06
    return units * size / 1000


def wrap_text(text: str, max_w: float, size: float, font: str = "F1") -> List[str]:
    """Greedy word wrap to max_w points. A word wider than a whole line is split by characters,
    starting on the current line, so nothing is ever cut off."""
    lines, line = [], ""
    for word in str(text).split():
        candidate = f"{line} {word}" if line else word
        if text_width(candidate, size, font) <= max_w:
            line = candidate
            continue
        if text_width(word, size, font) <= max_w:
            lines.append(line)
            line = word
            continue
        prefix = f"{line} " if line else ""
        while word:
            cut = len(word)
            while cut > 0 and text_width(prefix + word[:cut], size, font) > max_w:
                cut -= 1
            if cut == 0:
                if prefix:            # no room left on this line: start the word on a new one
                    lines.append(prefix.rstrip())
                    prefix = ""
                    continue
                cut = 1               # a single glyph wider than the line: place it anyway
            chunk, word = prefix + word[:cut], word[cut:]
            prefix = ""
            if word:
                lines.append(chunk)
            else:
                line = chunk
    if line:
        lines.append(line)
    return lines


def generate_passbook_pdf(
    cooperative: Dict[str, Any],
    farmer: Dict[str, Any],
    records: List[Dict[str, Any]],
    period_start: str,
    period_end: str,
    reference_no: Optional[str] = None,
    paid_amount: Optional[float] = None,
    deductions_amount: Optional[float] = None,
) -> bytes:
    """
    Generates a standards-compliant multi-page printable digital E-Passbook PDF.
    Meets all Section 1 requirements:
    - Multi-page pagination with repeated table headers and running page numbers
    - Detailed collection breakdown: Date, Session, Qty, Fat %, SNF %, Rate/L, Calculated Amount, Status
    - Summary section: Morning Qty, Evening Qty, Total Qty, Total Milk Value, Sessions Count, Corrected Count
    - Exact word-for-word legal clarification on calculated milk value vs confirmed payment
    - Unique reference number, generation timestamp, and digital verification seal

    paid_amount / deductions_amount: money actually paid for the settled records (from the
    completed bills) and the short-payment shortfall. When omitted, settled records are taken as
    paid in full. Voided records are left out.
    """
    pdf = SimplePDFBuilder()
    records = [r for r in records if str(r.get("record_status") or "").lower() != "void"]

    # DairySathi Design Palette
    c_primary = (0.14, 0.36, 0.23)       # #245C3A Forest Green
    c_leaf = (0.43, 0.68, 0.41)          # #6FAF68 Fresh Leaf Green
    c_accent = (0.95, 0.77, 0.35)        # #F2C45A Golden Yellow
    c_cream = (0.97, 0.97, 0.94)         # #F8F7EF Warm Cream
    c_dark = (0.14, 0.20, 0.16)          # #24332A Dark Charcoal
    c_gray = (0.45, 0.50, 0.47)
    c_white = (1.0, 1.0, 1.0)
    c_border = (0.85, 0.88, 0.85)
    c_pending = (0.75, 0.50, 0.10)
    c_settled = (0.14, 0.55, 0.25)
    c_corrected = (0.85, 0.45, 0.10)

    # Reference Number
    coop_code = cooperative.get("code", "KMF-COOP-01")
    farmer_uid = farmer.get("farmer_uid", "DS-FARM-001")
    if not reference_no:
        clean_s = period_start.replace('-', '')
        clean_e = period_end.replace('-', '')
        reference_no = f"DS-PB-{coop_code}-{farmer_uid}-{clean_s}-{clean_e}"

    # Aggregates Calculation
    total_litres = sum(float(r.get("quantity_litres", 0.0)) for r in records)
    morning_litres = sum(float(r.get("quantity_litres", 0.0)) for r in records if str(r.get("session", "")).lower() == "morning")
    evening_litres = sum(float(r.get("quantity_litres", 0.0)) for r in records if str(r.get("session", "")).lower() == "evening")
    total_amount = money_sum(r.get("total_amount", 0.0) for r in records)
    settled_value = money_sum(r.get("total_amount", 0.0) for r in records if r.get("payment_status") == "settled")
    paid_total = settled_value if paid_amount is None else q2(paid_amount)
    deductions = (q2(deductions_amount) if deductions_amount is not None
                  else q2(D(settled_value) - D(paid_total)))
    approved_amount = money_sum(r.get("total_amount", 0.0) for r in records if r.get("payment_status") == "approved")
    pending_amount = money_sum(r.get("total_amount", 0.0) for r in records if r.get("payment_status") not in ("settled", "approved"))
    session_count = len(records)
    corrected_count = sum(1 for r in records if r.get("record_status") == "corrected")

    valid_fats = [float(r["fat_percentage"]) for r in records if r.get("fat_percentage") is not None]
    avg_fat = sum(valid_fats) / len(valid_fats) if valid_fats else 0.0
    valid_snfs = [float(r["snf_percentage"]) for r in records if r.get("snf_percentage") is not None]
    avg_snf = sum(valid_snfs) / len(valid_snfs) if valid_snfs else 0.0

    # ------------------------------------------------------------------ layout geometry
    # Points on an A4 page (origin bottom-left). Rows fill each page down to just above the
    # footer; the totals/notice block goes on the last page when it fits, otherwise on its own page.
    ROW_H = 16
    ROWS_BOTTOM = 50          # lowest y a table row may reach (footer rule is at y=38)
    PAGE1_TABLE_TOP = 552     # bottom edge of the table header bar on page 1
    CONT_TABLE_TOP = 750      # ... on continuation pages
    DEDUCTIONS_ROW_H = 16 if deductions else 0   # extra totals row, only when there is a short payment
    SUMMARY_H = 144 + DEDUCTIONS_ROW_H  # totals rows + financial notice + verification seal
    SUMMARY_PAGE_TOP = 762    # where the block starts when it needs a page of its own

    def rows_capacity(table_top):
        return int((table_top - 2 - ROWS_BOTTOM) // ROW_H)

    cap_first, cap_next = rows_capacity(PAGE1_TABLE_TOP), rows_capacity(CONT_TABLE_TOP)
    pages = [records[:cap_first]]
    remaining = records[cap_first:]
    while remaining:
        pages.append(remaining[:cap_next])
        remaining = remaining[cap_next:]
    last_top = PAGE1_TABLE_TOP if len(pages) == 1 else CONT_TABLE_TOP
    last_rows_end = last_top - 2 - ROW_H * len(pages[-1]) - (28 if not records else 0)
    summary_on_own_page = last_rows_end - 8 - SUMMARY_H < ROWS_BOTTOM - 4
    total_pages = len(pages) + (1 if summary_on_own_page else 0)

    # Status column = payment status of the record; corrected records are flagged "(Adj.)".
    # (Previously this showed record_status first, so a settled record printed as "Recorded".)
    def row_status(rec):
        payment = str(rec.get("payment_status") or "pending").lower()
        label, color = {
            "settled": ("Settled", c_settled),
            "approved": ("Approved", c_primary),
        }.get(payment, ("Pending", c_pending))
        if str(rec.get("record_status") or "").lower() == "corrected":
            label += " (Adj.)"
        return label, color

    def text_fit(text, x, y, max_w, font="F1", size=8.5, rgb=c_dark, min_size=6.0):
        """Draws text, shrinking it (down to min_size) and only then truncating, so it never
        runs into the next column or off the page."""
        text = str(text)
        while size > min_size and text_width(text, size, font) > max_w:
            size = round(size - 0.25, 2)
        if text_width(text, size, font) > max_w:
            while text and text_width(text + "...", size, font) > max_w:
                text = text[:-1]
            text += "..."
        pdf.draw_text(text, x, y, font=font, size=size, rgb=rgb)

    def draw_table_headers(y_pos):
        pdf.draw_rect(35, y_pos, 525, 20, fill_rgb=c_primary)
        headers = [
            ("Date", 42), ("Session", 110), ("Qty (L)", 165), ("Fat %", 215),
            ("SNF %", 260), ("Rate/L", 305), ("Milk Value (INR)", 365), ("Status", 475),
        ]
        for title, x_pos in headers:
            pdf.draw_text(title, x_pos, y_pos + 6, font="F2", size=8, rgb=c_white)
        return y_pos - 2

    def draw_row(rec, i, y):
        bg = c_cream if i % 2 == 0 else c_white
        pdf.draw_rect(35, y - ROW_H, 525, ROW_H, fill_rgb=bg, stroke_rgb=c_border, line_width=0.5)
        fat = rec.get("fat_percentage")
        snf = rec.get("snf_percentage")
        r_status, st_color = row_status(rec)
        pdf.draw_text(str(rec.get("collection_date", "")), 42, y - 11, font="F1", size=8, rgb=c_dark)
        pdf.draw_text(str(rec.get("session", "")).capitalize(), 110, y - 11, font="F1", size=8, rgb=c_dark)
        pdf.draw_text(f"{float(rec.get('quantity_litres', 0.0)):.1f}", 165, y - 11, font="F2", size=8, rgb=c_dark)
        pdf.draw_text(f"{float(fat):.1f}%" if fat is not None else "-", 215, y - 11, font="F1", size=8, rgb=c_dark)
        pdf.draw_text(f"{float(snf):.1f}%" if snf is not None else "-", 260, y - 11, font="F1", size=8, rgb=c_dark)
        text_fit(f"INR {float(rec.get('rate_per_litre', 0.0)):.2f}", 305, y - 11, 55, size=8)
        text_fit(f"INR {float(rec.get('total_amount', 0.0)):,.2f}", 365, y - 11, 105, font="F2", size=8, rgb=c_primary)
        text_fit(r_status, 475, y - 11, 82, font="F2", size=8, rgb=st_color)

    gen_time_str = local_now().strftime("%d-%b-%Y %H:%M:%S")

    def draw_page_footer(current_page, max_pages):
        pdf.draw_line(35, 38, 560, 38, rgb=c_border, width=0.5)
        text_fit(f"Page {current_page} of {max_pages}  |  Ref: {reference_no}  |  Generated: {gen_time_str}",
                 40, 26, 515, size=7.5, rgb=c_gray)
        pdf.draw_text("DairySathi - Official Electronic Cooperative Statement", 40, 15, font="F1", size=7.5, rgb=c_gray)

    coop_name = cooperative.get("name", "Dairy Cooperative Society Ltd.")
    coop_locality = cooperative.get("locality", "Karnataka")
    coop_phone = cooperative.get("contact_phone", "080-12345678")
    coop_address = cooperative.get("address") or f"{coop_locality}, Karnataka"
    farmer_name = farmer.get("full_name", "Farmer")
    farmer_phone = farmer.get("phone", "N/A")
    farmer_village = farmer.get("village", "N/A")
    farmer_bank = farmer.get("bank_account_no", "N/A")
    farmer_ifsc = farmer.get("ifsc_code", "N/A")

    def draw_first_page_header():
        pdf.draw_rect(0, 735, 595, 107, fill_rgb=c_primary)
        pdf.draw_text("DAIRYSATHI MILK E-PASSBOOK", 40, 810, font="F2", size=17, rgb=c_white)
        text_fit(f"{coop_name}  (Code: {coop_code})", 40, 790, 515, font="F2", size=11, rgb=c_accent)
        text_fit(f"Address: {coop_address}  |  Contact: {coop_phone}", 40, 773, 515, size=8.5, rgb=c_cream)
        text_fit(f"Statement Reference: {reference_no}", 40, 758, 515, font="F2", size=8.5, rgb=c_white)
        pdf.draw_text(f"Statement Period: {period_start} to {period_end}", 40, 744, font="F1", size=8.5, rgb=c_accent)

        # Farmer information card (two columns of 210pt each)
        pdf.draw_rect(35, 655, 525, 70, fill_rgb=c_cream, stroke_rgb=c_leaf, line_width=1.2)
        pdf.draw_text("REGISTERED MEMBER PROFILE", 48, 710, font="F2", size=9, rgb=c_primary)
        # The farmer's name is never truncated: if it does not fit one line at a readable size it
        # wraps onto as many lines as needed (left column is 270pt wide, right column starts at
        # x=330), shrinking the font only when the wrapped name, UID and village would otherwise
        # run below the card (village baseline >= NAME_FLOOR). Any name up to the 150-character
        # limit fits; only longer ones could ever end in "...".
        name_line = f"Farmer Name: {farmer_name}"
        if text_width(name_line, 8.5, "F2") <= 270:
            text_fit(name_line, 48, 695, 270, font="F2", size=9.5)
            uid_y, village_y = 680, 665
        else:
            NAME_FLOOR, MIN_NAME_SIZE = 659, 5.5
            size = 8.5
            while True:
                lines = wrap_text(name_line, 270, size, "F2")
                top = 697 + 2 * (8.5 - size)   # smaller text may start closer to the card title
                step = size + 1.5              # 697/687 at 8.5pt: the original two-line layout
                uid_y = top - step * (len(lines) - 1) - 11
                if uid_y - 11 >= NAME_FLOOR or size <= MIN_NAME_SIZE:
                    break
                size = round(size - 0.25, 2)
            max_lines = int((top - 22 - NAME_FLOOR) // step) + 1
            if len(lines) > max_lines:
                lines = lines[:max_lines]
                while lines[-1] and text_width(lines[-1] + "...", size, "F2") > 270:
                    lines[-1] = lines[-1][:-1]
                lines[-1] += "..."
            for i, line in enumerate(lines):
                pdf.draw_text(line, 48, top - step * i, font="F2", size=size, rgb=c_dark)
            uid_y = top - step * (len(lines) - 1) - 11
            village_y = uid_y - 11
        text_fit(f"Farmer UID: {farmer_uid}", 48, uid_y, 270)
        text_fit(f"Village / Locality: {farmer_village}", 48, village_y, 270)
        text_fit(f"Registered Phone: {farmer_phone}", 330, 695, 222)
        text_fit(f"Bank Account: {farmer_bank}", 330, 680, 222)
        text_fit(f"IFSC Code: {farmer_ifsc}", 330, 665, 222)

        # Six summary cards
        card_y, card_w, card_gap, card_h = 600, 83, 5, 45
        cards = [
            ("TOTAL QTY", f"{total_litres:.1f} L", c_primary, 10),
            ("MORNING QTY", f"{morning_litres:.1f} L", c_dark, 9.5),
            ("EVENING QTY", f"{evening_litres:.1f} L", c_dark, 9.5),
            ("AVG FAT / SNF", f"{avg_fat:.1f}% / {avg_snf:.1f}%", c_dark, 8.5),
            ("SESSIONS (ADJ)", f"{session_count} ({corrected_count} adj)", c_dark, 9),
            ("GROSS VALUE", f"INR {total_amount:,.2f}", c_primary, 9),
        ]
        for i, (label, value, color, size) in enumerate(cards):
            x = 35 + (card_w + card_gap) * i
            last = i == len(cards) - 1
            pdf.draw_rect(x, card_y, card_w + (3 if last else 0), card_h,
                          fill_rgb=c_cream if last else c_white, stroke_rgb=c_leaf if last else c_border, line_width=1)
            pdf.draw_text(label, x + 5, card_y + 30, font="F2" if last else "F1", size=6.5, rgb=c_primary if last else c_gray)
            text_fit(value, x + 5, card_y + 12, card_w - 8, font="F2", size=size, rgb=color)

        # Section title sits in the gap between the cards (bottom y=600) and the table header bar
        # (top y=572); it used to be drawn at y=565 and the header bar painted over it.
        pdf.draw_text("DETAILED COLLECTION & QUALITY INTAKE LOG", 35, 580, font="F2", size=9.5, rgb=c_primary)

    def draw_continuation_header():
        pdf.draw_rect(0, 775, 595, 67, fill_rgb=c_primary)
        pdf.draw_text("DAIRYSATHI MILK E-PASSBOOK (CONTINUATION SHEET)", 40, 818, font="F2", size=13, rgb=c_white)
        subtitle = f"{coop_name}  |  Farmer: {farmer_name} ({farmer_uid})"
        if text_width(subtitle, 8, "F1") > 515:  # both names long: the farmer matters most on this sheet
            subtitle = f"Farmer: {farmer_name} ({farmer_uid})"
        text_fit(subtitle, 40, 800, 515, size=9.5, rgb=c_accent)
        text_fit(f"Statement Ref: {reference_no}  |  Period: {period_start} to {period_end}", 40, 786, 515, size=8, rgb=c_cream)

    def draw_final_summary_and_notice(cur_y):
        # Totals rows
        pdf.draw_rect(35, cur_y - 18, 525, 18, fill_rgb=c_cream, stroke_rgb=c_leaf, line_width=1)
        text_fit(f"PERIOD TOTAL: {total_litres:.1f} L (Morn: {morning_litres:.1f}L | Eve: {evening_litres:.1f}L)",
                 42, cur_y - 13, 290, font="F2", size=8, rgb=c_primary)
        text_fit(f"Total Milk Value: INR {total_amount:,.2f}", 340, cur_y - 13, 215, font="F2", size=8.5, rgb=c_primary)
        cur_y -= 18
        pdf.draw_rect(35, cur_y - 16, 525, 16, fill_rgb=c_white, stroke_rgb=c_leaf, line_width=0.8)
        text_fit(f"Paid (settled): INR {paid_total:,.2f}", 42, cur_y - 11, 165, font="F2", size=8, rgb=c_settled)
        text_fit(f"Approved, awaiting payment: INR {approved_amount:,.2f}", 215, cur_y - 11, 198, font="F2", size=8, rgb=c_primary)
        text_fit(f"Pending approval: INR {pending_amount:,.2f}", 420, cur_y - 11, 135, font="F2", size=8, rgb=c_pending)
        cur_y -= 16
        if DEDUCTIONS_ROW_H:
            # Short payments: settled milk value that was not paid (deducted, see the bill's note).
            pdf.draw_rect(35, cur_y - 16, 525, 16, fill_rgb=c_white, stroke_rgb=c_leaf, line_width=0.8)
            text_fit(f"Deductions / short payment: INR {deductions:,.2f}  (settled milk value "
                     f"INR {settled_value:,.2f} - paid INR {paid_total:,.2f})",
                     42, cur_y - 11, 513, font="F2", size=8, rgb=c_corrected)
            cur_y -= 16
        cur_y -= 8

        # Critical financial clarification (Section 1.2 requirement, word for word)
        pdf.draw_rect(35, cur_y - 48, 525, 46, fill_rgb=c_cream, stroke_rgb=c_accent, line_width=1.2)
        pdf.draw_text("IMPORTANT FINANCIAL CLARIFICATION & NOTICE:", 45, cur_y - 12, font="F2", size=8, rgb=c_pending)
        pdf.draw_text("Milk value shown in this passbook represents the calculated value of recorded milk collections.",
                      45, cur_y - 25, font="F1", size=7.5, rgb=c_dark)
        text_fit("It does not confirm that payment has been made. Payment status is shown only when verified payment records are available.",
                 45, cur_y - 37, 505, font="F2", size=7.5)
        cur_y -= 54

        # Official stamp and certification box
        pdf.draw_rect(35, cur_y - 40, 525, 38, fill_rgb=c_white, stroke_rgb=c_border)
        pdf.draw_text("OFFICIAL COOPERATIVE VERIFICATION & SIGNATURE SEAL:", 45, cur_y - 12, font="F2", size=7.5, rgb=c_primary)
        pdf.draw_text("1. All milk intakes logged through calibrated dairy cooperative weighing and testing equipment.",
                      45, cur_y - 23, font="F1", size=7, rgb=c_dark)
        pdf.draw_text("2. Inquiries regarding weights, Fat/SNF tests or adjustments must be reported within 3 days.",
                      45, cur_y - 33, font="F1", size=7, rgb=c_dark)
        pdf.draw_text("Digital System Verified", 420, cur_y - 15, font="F2", size=7.5, rgb=c_primary)
        pdf.draw_line(410, cur_y - 22, 535, cur_y - 22, rgb=c_leaf, width=1)
        pdf.draw_text("Issued by Secretary / Admin", 420, cur_y - 32, font="F1", size=6.5, rgb=c_gray)

    # ------------------------------------------------------------------ pages
    for page_no, page_records in enumerate(pages, start=1):
        if page_no == 1:
            draw_first_page_header()
            y = draw_table_headers(PAGE1_TABLE_TOP)
        else:
            draw_continuation_header()
            y = draw_table_headers(CONT_TABLE_TOP)
        for i, rec in enumerate(page_records):
            draw_row(rec, i, y)
            y -= ROW_H
        if not records:
            pdf.draw_rect(35, y - 28, 525, 28, fill_rgb=c_white, stroke_rgb=c_border)
            pdf.draw_text("No milk collection records found for this farmer in the selected statement period.",
                          95, y - 17, font="F1", size=8.5, rgb=c_gray)
            y -= 28
        if page_no == len(pages) and not summary_on_own_page:
            draw_final_summary_and_notice(y - 8)
        draw_page_footer(page_no, total_pages)
        pdf.finish_page()

    if summary_on_own_page:
        draw_continuation_header()
        draw_final_summary_and_notice(SUMMARY_PAGE_TOP)
        draw_page_footer(total_pages, total_pages)
        pdf.finish_page()

    return pdf.build()
