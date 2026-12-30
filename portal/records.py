"""Excel, e-mail and saving to Supabase."""
import os
import re
import smtplib
import vision as core
from datetime import datetime, timedelta, timezone
from flask import Response, jsonify, request
from portal.config import SECRETS, app
from portal.runtime import CLASS_TREE, DIVISIONS, FACULTY_ROWS, NEED_CLASS, OPENPYXL_HELP, SENDER, SUBJECT_ROWS, _meta, current_lists, snapshot, state, store


@app.get("/export.xlsx")
def export_xlsx():
    st = state()
    if not (st["rows"] or st["marks"]):
        return Response("Scan at least one class photo first.", status=400)
    if not core.class_chosen(st["klass"]):
        return Response(NEED_CLASS, status=400)
    try:
        data = core.to_xlsx_bytes(snapshot(st)["lists"], _meta(request.args, st))
    except ImportError:
        return Response(OPENPYXL_HELP, status=500)
    name = f"attendance_{datetime.now():%d-%m-%Y_%H%M}.xlsx"
    return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


@app.post("/api/email")
def email():
    st = state()
    body = request.get_json(silent=True) or {}
    to = str(body.get("recipient", "")).strip()
    if "@" not in to:
        return jsonify(error="Enter a valid email address."), 400
    if not (st["rows"] or st["marks"]):
        return jsonify(error="Scan at least one class photo first."), 400
    if not core.class_chosen(st["klass"]):
        return jsonify(error=NEED_CLASS), 400

    mail = SECRETS.get("email", {})
    login = os.environ.get("BREVO_SMTP_LOGIN") or mail.get("smtp_login")
    key = os.environ.get("BREVO_SMTP_KEY") or mail.get("smtp_key")
    if not (SENDER and login and key):
        return jsonify(error="Email is not set up: add smtp_login and smtp_key under [email] in config/secrets.toml."), 500
    try:
        lists = snapshot(st)["lists"]
        subject, text, html, xlsx, fname = core.build_attendance_email(lists, _meta(body, st))
        msg = core.build_message(SENDER, to, subject, text, html, xlsx, fname, mime=core.XLSX_MIME)
        core.send_message(msg, login, key)
    except ImportError:
        return jsonify(error=OPENPYXL_HELP), 500
    except smtplib.SMTPAuthenticationError:
        return jsonify(error="Brevo rejected the login. Check smtp_login and smtp_key in config/secrets.toml."), 500
    except Exception as e:
        return jsonify(error=f"Could not send the email: {e}"), 500
    return jsonify(ok=True)


IST = timezone(timedelta(hours=5, minutes=30))
PERIODS = ["08:30-09:25", "09:25-10:20", "10:30-11:25", "12:20-13:15",
           "13:15-14:10", "14:10-15:05", "15:10-16:00", "16:00-16:50",
           "16:55-17:45", "17:45-18:25"]      # slot 1..10


def _key(text):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"(?i)\b(lab|laboratory)\b", "", str(text)))\
        .lower()


def _current_slot(now):
    clock = now.strftime("%H:%M")
    started = [i for i, p in enumerate(PERIODS, 1) if p[:5] <= clock]
    return started[-1] if started else 1


def _subject_code(name, lab, klass, dept_code):
    wanted = "L" if lab else "T"
    found = [s["subject_code"] for s in SUBJECT_ROWS
             if _key(s["subject_name"]) == _key(name) and s["subject_code"].upper().endswith(wanted)]
    if len(found) > 1:                                  # prefer the one this division is actually taught
        for d in DIVISIONS:
            if (d["dept_code"], d["year_of_study"], d["division"]) == (dept_code, klass["year"], klass["division"]):
                found = [c for c in found if c in (d.get("teaching") or {})] or found
    if len(found) != 1:
        raise ValueError(f"No single {'lab' if lab else 'theory'} subject code in Supabase for '{name}'.")
    return found[0]


def _marks(st, lists, session_id, faculty_id, students_in_session):
    best = {}
    for row in st["rows"]:
        if row["Status"] == "Present" and row.get("Confidence %") not in (None, ""):
            best[row["PRN"]] = max(best.get(row["PRN"], 0), float(row["Confidence %"]) / 100)
    groups = {i["prn"]: i["group"] for i in lists["roster"]}
    visitors = [p for p, m in st["marks"].items() if m["kind"] == "added"]
    now = datetime.now(IST).isoformat()
    out = []
    for prn in [*students_in_session, *visitors]:
        mark, group = st["marks"].get(prn), groups.get(prn, "absent")
        visitor = prn in visitors
        present = visitor or group in ("present", "official")          # official duty counts as present
        manual = bool(mark)
        reason = None
        if mark and mark.get("reason"):
            reason = mark["reason"] if mark["kind"] != "od" else f"Official duty ({mark['category']}): {mark['reason']}"
        proof_path = None
        if mark and mark.get("proof"):
            ext, mime, data = mark["proof"]
            proof_path = f"{session_id}/{prn}.{ext}"
            store.upload_proof(proof_path, data, mime)
        out.append({"proof_path": proof_path, "session_id": session_id, "prn": prn, "status": "present" if present else "absent",
                    "method": "manual" if manual else "face" if present else "system",
                    "confidence": min(1.0, best[prn]) if prn in best else None,
                    "marked_by": faculty_id if manual else None, "marked_at": now,
                    "reason": reason, "visitor": visitor})
    return out


@app.post("/api/save_attendance")
def save_attendance():
    st, body = state(), request.get_json(silent=True) or {}
    klass = st["klass"]
    if st.get("demo"):
        return jsonify(error="Demo mode: attendance is not saved to Supabase."), 400
    if not core.class_chosen(klass):
        return jsonify(error=NEED_CLASS), 400
    if not (st["rows"] or st["marks"]):
        return jsonify(error="Scan at least one class photo first."), 400
    faculty = st.get("faculty_id")
    if not faculty:                                     # standalone testing only (REQUIRE_LOGIN off)
        faculty = next((f["faculty_id"] for f in FACULTY_ROWS if f["full_name"] == body.get("faculty")), None)
    if not faculty:
        return jsonify(error="Select the faculty first."), 400
    try:
        lab = klass.get("session") == "lab"
        dept = CLASS_TREE[klass["dept"]]["code"]
        subject = st.get("subject_code") or _subject_code(body.get("subject", ""), lab, klass, dept)
        now = datetime.now(IST)
        key = {"p_dept": dept, "p_year": klass["year"], "p_division": klass["division"], "p_subject": subject,
               "p_date": st.get("date") or now.date().isoformat(), "p_batch": klass["batch"] if lab else None, "p_extra": st.get("extra", False),
               "p_slot": next((i for i, x in enumerate(PERIODS, 1) if x[:5] == st.get("start")), _current_slot(now))}
        existing = store.table("attendance_sessions", "session_id", **{
            "dept_code": f"eq.{dept}", "year_of_study": f"eq.{klass['year']}", "division": f"eq.{klass['division']}",
            "subject_code": f"eq.{subject}", "batch": f"eq.{klass['batch']}" if lab else "is.null",
            "session_date": f"eq.{key['p_date']}", "slot": f"eq.{key['p_slot']}", "state": "neq.cancelled"})
        if existing and existing[0]["state"] != "draft":
            raise ValueError("This class is already saved for this period. Correct it from the faculty dashboard.")
        if existing and existing[0]["faculty_id"] != faculty:
            raise ValueError("Another faculty has an unsaved session for this class and period.")
        sid = existing[0]["session_id"] if existing else store.rpc("start_session", {**key, "p_faculty": faculty})
        enrolled = [m["prn"] for m in store.table("attendance_marks", "prn",
                                                  session_id=f"eq.{sid}", visitor="eq.false")]
        store.call("POST", "/rest/v1/attendance_marks", params={"on_conflict": "session_id,prn"},
                   headers={"Prefer": "resolution=merge-duplicates"},
                   json=_marks(st, current_lists(st), sid, faculty, enrolled))
        result = store.rpc("finalize_session", {"p_session": sid})
    except (ValueError, RuntimeError, OSError) as e:
        print(f"save attendance failed: {e}", flush=True)
        return jsonify(error=str(e)), 400
    return jsonify(result)
