"""Main page and dashboard launch."""
import re
from datetime import date
from flask import jsonify, render_template, request
from portal.config import REQUIRE_LOGIN, app
from portal.runtime import CLASS_TREE, FACULTY, FACULTY_ROWS, REGISTERED, SENDER, SUBJECTS, SUBJECT_ROWS, snapshot, state, store, students


# ---------------------------------------------------------------- pages + API
@app.get("/")
def index():
    return render_template("index.html", student_count=len(students), db_count=len(REGISTERED), sender=SENDER,
                           faculty=FACULTY, subjects=SUBJECTS, class_tree=CLASS_TREE)


@app.post("/api/class")
def set_class():
    """The user picked dept / year / division (+ session type and batch). Only a combination that exists in the
    data/classes files is accepted; anything else clears the selection (so the red list stays empty instead of
    showing wrong students).
      theory = the whole division sits together  -> batch is ignored ("ALL")
      lab    = only one batch sits together      -> a real batch must be chosen"""
    body = request.get_json(silent=True) or {}
    dept, year, div, batch = (str(body.get(k, "")).strip() for k in ("dept", "year", "division", "batch"))
    kind = "lab" if str(body.get("kind", "")).strip().lower() == "lab" else "theory"
    batches = CLASS_TREE.get(dept, {}).get("years", {}).get(year, {}).get("divisions", {}).get(div)
    st = state()
    if batches is not None:
        st["klass"] = {"dept": dept, "year": year, "division": div, "session": kind,
                       "batch": "ALL" if kind == "theory" else (batch if batch in batches else "")}
    else:
        st["klass"] = {}
    return jsonify(snapshot(st))


@app.get("/api/state")
def get_state():
    """Used when the page (re)loads, so a refresh does not lose the lists."""
    return jsonify(snapshot(state()))


PROTECTED = ("/api/", "/export", "/email", "/photo", "/proof")


@app.before_request
def require_faculty():
    path = request.path
    if REQUIRE_LOGIN and path != "/api/launch" and path.startswith(PROTECTED) and not state().get("faculty_id"):
        return jsonify(error="Open the portal from the faculty dashboard after signing in."), 401


def _faculty_from_token(token):
    try:
        user = store.call("GET", "/auth/v1/user", headers={"Authorization": "Bearer " + token}).json()
    except RuntimeError:
        return None
    email = (user.get("email") or "").lower()
    return next((f for f in FACULTY_ROWS if (user.get("id") and f.get("user_id") == user["id"])
                 or (email and f["college_email"].lower() == email)), None)


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _class(q):
    """Dashboard values -> the portal's dept / year / division / batch ('' where it cannot be told)."""
    dept = next((k for k, d in CLASS_TREE.items()
                 if q.get("dept") in (k, d["code"]) or _norm(q.get("deptName")) == _norm(d["name"])), "")
    div, batch = q.get("division", ""), q.get("batch", "")
    years = [y for y, v in CLASS_TREE.get(dept, {}).get("years", {}).items()
             if div in v["divisions"] and (not batch or batch in v["divisions"][div])]
    year = q.get("year") if q.get("year") in years else years[0] if len(years) == 1 else ""
    return {"dept": dept, "year": year, "division": div, "batch": batch, "kind": "lab" if batch else "theory"}


@app.post("/api/launch")
def launch():
    body = request.get_json(silent=True) or {}
    q = {k: str(v) for k, v in (body.get("lecture") or {}).items()}
    st = state()
    faculty = _faculty_from_token(body["token"]) if body.get("token") else None
    subject = next((s["subject_name"] for s in SUBJECT_ROWS if s["subject_code"] == q.get("subject")),
                   q.get("name", ""))
    signature = (q.get("subject"), q.get("date"), q.get("start"), q.get("extra"), q.get("demo"), q.get("division"), q.get("batch"),
                 faculty and faculty["faculty_id"])
    if st.get("lecture") != signature:                  # a different lecture: never carry old scans over
        st["rows"].clear()
        st["marks"].clear()
        st["skipped"].clear()
    st["lecture"] = signature
    st["faculty_id"] = faculty and faculty["faculty_id"]
    st["subject_code"] = q.get("subject") if any(s["subject_code"] == q.get("subject") for s in SUBJECT_ROWS) else None
    try:
        st["date"] = min(date.fromisoformat(q.get("date", "")), date.today()).isoformat()
    except ValueError:
        st["date"] = None
    st["start"] = q.get("start") or None
    st["extra"] = q.get("extra") == "1"
    st["demo"] = q.get("demo") == "1"
    return jsonify(faculty=faculty["full_name"] if faculty else "", subject=subject, demo=st["demo"], **_class(q))
