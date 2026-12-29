"""Excel sheet and e-mail."""
import io
import pandas as pd
import re
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from vision.settings import COLORS, LIST_ORDER


# ============================================================== 4. Excel sheet + e-mail
_COLS = [("name", "Name"), ("prn", "PRN"), ("division", "Division"), ("batch", "Batch"),
         ("time", "First captured"), ("remark", "Remarks")]


def _frame(items):
    """List of item dicts -> DataFrame with the _COLS columns (used by the e-mail tables)."""
    return pd.DataFrame([{h: i.get(k, "") for k, h in _COLS} for i in items], columns=[h for _, h in _COLS])


def _visible(lists):
    """Lists as they go into the sheet / e-mail: blue students the user chose NOT to add are left out."""
    return {key: [s for s in lists.get(key, []) if s.get("state") != "skipped"] for key, _ in LIST_ORDER}


# Header details shown in the Excel sheet and the e-mail: (key in `meta`, label)
META_LABELS = (("subject", "Subject"), ("faculty", "Faculty"), ("class", "Class"), ("slot", "Time slot"))


def _meta_details(meta):
    """['Subject: DBMS', 'Faculty: ...', 'Class: ...', 'Time slot: 09:00 - 10:00'] - only the filled ones."""
    return [f"{label}: {meta[key]}" for key, label in META_LABELS if meta.get(key)]


def to_xlsx_bytes(lists, meta=None, generated_at=None):
    """ONE sheet, colour-coded groups in this order: green (present), purple (official duty), yellow (not
    identified), blue (other class), red (absent). Layout: title, subject/faculty/class line, coloured counts,
    then the table. Needs `pip install openpyxl`."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.properties import PageSetupProperties

    lists = _visible(lists)                        # blue students the user declined are not exported
    meta, generated_at = meta or {}, generated_at or datetime.now()
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"
    # small style helpers: arial() = font, solid() = background fill, box = thin grey cell border
    arial = lambda **kw: Font(name="Arial", size=kw.pop("size", 10), **kw)
    solid = lambda hex_: PatternFill("solid", start_color=hex_, end_color=hex_)
    line = Side(style="thin", color="BFBFBF")
    box = Border(left=line, right=line, top=line, bottom=line)

    ws["A1"] = "MIT-VisionAuth Attendance"
    ws["A1"].font = arial(size=14, bold=True)
    ws["A2"] = "   |   ".join(_meta_details(meta) + [f"Generated: {generated_at:%d-%m-%Y %H:%M}"])
    ws["A2"].font = arial(color="595959")

    for r, (key, status) in enumerate(LIST_ORDER, start=3):          # coloured counts = the legend
        bg, fg = COLORS[status]
        for c, v in ((2, status), (3, len(lists[key]))):
            cell = ws.cell(r, c, v)
            cell.fill, cell.font, cell.border = solid(bg), arial(bold=True, color=fg), box
        ws.cell(r, 3).alignment = Alignment(horizontal="center")

    head = 3 + len(LIST_ORDER) + 1                 # row number of the table header (after title, details, legend, blank row)
    headers = ["No.", "Status", "Name", "PRN", "Division", "Batch", "First captured", "Remarks"]
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(head, c, h)
        cell.fill, cell.font, cell.border = solid("1F2937"), arial(bold=True, color="FFFFFF"), box

    r = head + 1                                   # next free row; the table is written group by group
    for key, status in LIST_ORDER:
        bg, fg = COLORS[status]
        for n, s in enumerate(lists[key], start=1):
            values = [n, s.get("status") or status, s["name"], str(s["prn"]), s["division"], s["batch"], s["time"], s["remark"]]
            for c, v in enumerate(values, start=1):
                cell = ws.cell(r, c, v)
                cell.fill, cell.border = solid(bg), box
                cell.font = arial(bold=(c == 2), color=fg if c == 2 else "000000")
                cell.alignment = Alignment(vertical="top", wrap_text=c in (2, 3, 8))
                if c == 4:
                    cell.number_format = "@"                       # keep PRN as text (no 2.02601E+11)
            r += 1

    for col, width in zip("ABCDEFGH", (6, 30, 34, 16, 10, 10, 18, 80)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = f"A{head + 1}"               # header row stays visible while scrolling
    ws.auto_filter.ref = f"A{head}:H{max(r - 1, head)}"
    ws.page_setup.orientation = "landscape"                       # prints on one page width
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _html_table(df, row_bg="#ffffff"):
    """DataFrame -> inline-styled HTML table (e-mail clients ignore <style> blocks)."""
    t = df.to_html(index=False, border=0)
    t = re.sub(r"<table[^>]*>", '<table style="border-collapse:collapse;font-size:13px">', t, count=1)
    t = t.replace("<th>", '<th style="border:1px solid #d0d7e2;padding:6px 8px;background:#f3f6fb;color:#000000;text-align:left">')
    return t.replace("<td>", f'<td style="border:1px solid #d0d7e2;padding:6px 8px;background:{row_bg};color:#000000">')


def build_attendance_email(lists, meta=None, generated_at=None):
    """-> (subject, plain text, html, xlsx bytes, xlsx file name). The e-mail repeats the three lists in colour."""
    meta, generated_at = meta or {}, generated_at or datetime.now()
    lists = _visible(lists)
    when = f"{generated_at:%d-%m-%Y %H:%M}"
    subject = (f"MIT-VisionAuth Attendance Summary"
               f"{' - ' + meta['subject'] if meta.get('subject') else ''} - {generated_at:%d-%m-%Y}")
    info = _meta_details(meta)
    counts = " | ".join(f"{status}: {len(lists[key])}" for key, status in LIST_ORDER)

    # Build the plain-text and HTML bodies side by side (clients that cannot show HTML use the text one)
    text = f"MIT-VisionAuth Attendance Summary\n{chr(10).join(info)}\nGenerated: {when}\n{counts}\n"
    html = (f'<div style="font-family:Arial,sans-serif;color:#000000;background:#ffffff;padding:8px">'
            f'<h2 style="color:#000000">MIT-VisionAuth Attendance Summary</h2>'
            f'<p style="color:#000000">{" | ".join(info + [f"Generated: {when}"])}</p>')
    for key, status in LIST_ORDER:
        bg, fg = COLORS[status]
        df = _frame(lists[key])
        text += f"\n{status.upper()} ({len(df)})\n{df.to_string(index=False) if len(df) else '-'}\n"
        html += (f'<h3 style="color:#{fg};background:#{bg};padding:6px 8px;margin:16px 0 6px">{status} ({len(df)})</h3>'
                 f'{_html_table(df, "#" + bg) if len(df) else "<p>-</p>"}')
    html += "</div>"
    return subject, text, html, to_xlsx_bytes(lists, meta, generated_at), f"attendance_{generated_at:%d-%m-%Y_%H%M}.xlsx"


def build_message(sender, recipient, subject, text, html, attach_bytes, attach_name, mime=("text", "csv")):
    """Assemble the e-mail: text + HTML body and one attachment. Pass mime=XLSX_MIME for the Excel sheet."""
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, recipient
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    msg.add_attachment(attach_bytes, maintype=mime[0], subtype=mime[1], filename=attach_name)
    return msg


XLSX_MIME = ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def send_message(msg, login, smtp_key):
    """Send through Brevo SMTP. login = the SMTP login, smtp_key = the SMTP key (both from Brevo > SMTP & API)."""
    with smtplib.SMTP("smtp-relay.brevo.com", 587, timeout=30) as server:
        server.starttls(context=ssl.create_default_context())
        server.login(login, smtp_key)
        server.send_message(msg)
