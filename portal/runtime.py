"""Start-up data, per-browser state, photo cleanup."""
import cv2
import importlib.util
import io
import os
import secrets
import sys
import threading
import time
import vision as core
from datetime import datetime
from flask import jsonify, session, url_for
from portal.config import PURGE_EVERY_SECONDS, SECRETS


T0 = time.time()


def tick(msg):
    print(f"[{time.time() - T0:5.1f}s] {msg}", flush=True)


# openpyxl writes the Excel sheet. It must be installed in THE SAME Python that runs this portal, so the message
# below names that exact interpreter (sys.executable): copy the command as it is.
OPENPYXL_HELP = ("Excel export needs openpyxl in the Python that runs this portal. Close the portal, then run:  "
                 f'"{sys.executable}" -m pip install openpyxl   and start the portal again.')


if importlib.util.find_spec("openpyxl") is None:
    tick("WARNING: " + OPENPYXL_HELP)


# ---------------------------------------------------------------- start-up: face db, model, student list
store = core.Supabase(os.environ.get("SUPABASE_URL") or SECRETS.get("supabase", {}).get("url"),
                      os.environ.get("SUPABASE_SERVICE_KEY") or SECRETS.get("supabase", {}).get("secret_key"))

face_db = core.load_face_db(store); tick("face database loaded")


THRESHOLD = face_db[2]["threshold"]


REGISTERED = {core.clean_prn(p) for p in face_db[1]}      # PRNs that have a face stored


_m = {}


def _load_model():
    try:
        _m["model"] = core.load_model()
    except BaseException as e:
        _m["err"] = e


_t = threading.Thread(target=_load_model, daemon=True); _t.start()   # the model loads while the student sheet is fetched


CLASS_TREE, students, FACULTY_ROWS, SUBJECT_ROWS, DIVISIONS = core.load_directory(store)
FACULTY = [{"name": f["full_name"], "email": f["college_email"]} for f in FACULTY_ROWS]
SUBJECTS = sorted({s["subject_name"] for s in SUBJECT_ROWS})
tick(f"Supabase: {len(students)} students, {len(FACULTY)} faculty, {len(SUBJECTS)} subjects")


_t.join()
if "err" in _m:
    raise _m["err"]
model = _m["model"]; tick("face model ready")


SENDER = os.environ.get("EMAIL_SENDER") or SECRETS.get("email", {}).get("sender") or "admin.visionauth@gmail.com"


# ---------------------------------------------------------------- per-browser session state
# sid -> {"sid", "rows": every detected face, "n": photo counter, "klass": class,
#         "marks": {prn: faculty decision (confirmed face / official duty / added from another class)},
#         "skipped": PRNs of other-class students the user chose NOT to add}
SESSIONS, LOCK = {}, threading.Lock()


def state():
    session.permanent = True
    sid = session.setdefault("sid", secrets.token_hex(8))      # 16 hex characters (also used in photo file names)
    with LOCK:
        return SESSIONS.setdefault(sid, {"sid": sid, "rows": [], "n": 0, "klass": {}, "marks": {}, "skipped": set()})


def snapshot(st):
    """Everything the page needs to redraw itself: the colour lists + the saved photos."""
    try:
        saved = core.list_saved_photos(store, st["sid"])
    except Exception as e:                                  # a network hiccup must not break attendance
        print(f"could not list saved photos: {e}", flush=True)
        saved = []
    photos = [{"capture": p["capture"], "time": p["captured_at"], "expires_in": p["expires_in"],
               **{kind: url_for("photo", name=name) for kind, name in p["files"].items()}}
              for p in saved]
    lists = current_lists(st)
    return {"lists": lists, "photos": photos, "has_data": bool(st["rows"] or st["marks"]),
            "class_ok": core.class_chosen(st["klass"]),
            "class_size": core.class_size(students, st["klass"])}


def current_lists(st):
    return core.build_lists(st["rows"], students, REGISTERED, THRESHOLD, st["klass"], st["marks"], st["skipped"])


def jpeg_from_pil(img, quality=88):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)       # re-encoding also strips GPS/EXIF data from the stored original
    return buf.getvalue()


def jpeg_from_bgr(bgr, quality=85):
    return cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


# ---------------------------------------------------------------- decisions: other-class students, yellow faces, official duty
MIN_REASON, OD_CATEGORIES = 10, ("Event", "Hackathon", "Conference", "Other")


NEED_FACULTY = "Select the faculty in Class details first: the confirmation is recorded in their name."


REASON_HELP = f"Write a proper reason (at least {MIN_REASON} characters)."


def _fail(message):
    return jsonify(error=message), 400


def _reason(text):
    """Reason text with tidy spacing, or None if it is too short / too long to be a proper reason."""
    t = " ".join(str(text or "").split())
    return t if MIN_REASON <= len(t) <= 500 else None


def _by(source):
    return str(source.get("by", "")).strip()[:100]       # faculty name chosen on the page


def _now():
    return datetime.now().strftime(core.TIME_FMT)


def _meta(source, st):
    """Subject, faculty and class chosen on the page (shown in the Excel header and the e-mail)."""
    return {"subject": str(source.get("subject", "")).strip(), "faculty": str(source.get("faculty", "")).strip(),
            "class": core.class_label(st["klass"])}


NEED_CLASS = ("Select the class in Class details first (department, year, division and, for a lab, the batch), "
             "so the absent list shows the right students.")


# ---------------------------------------------------------------- 24-hour class-photo sweeper
def _purge_loop():
    """Runs forever in the background: removes photos older than 24 h even if nobody uses the portal."""
    while True:
        try:
            removed = core.purge_expired_photos(store)
            if removed:
                tick(f"deleted {removed} expired class photo file(s)")
        except Exception as e:
            tick(f"photo sweep failed: {e}")
        time.sleep(PURGE_EVERY_SECONDS)


threading.Thread(target=_purge_loop, daemon=True).start()
