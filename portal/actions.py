"""Scanning and faculty decisions."""
import base64
import cv2
import io
import vision as core
from PIL import Image, ImageOps
from datetime import datetime
from vision.settings import PROOF_MAX_BYTES
from flask import Response, jsonify, request
from portal.config import app
from portal.runtime import NEED_FACULTY, OD_CATEGORIES, REASON_HELP, _by, _fail, _now, _reason, current_lists, face_db, jpeg_from_bgr, jpeg_from_pil, model, snapshot, state, store, students


@app.post("/api/recognize")
def recognize():
    """One photo in (camera frame or upload) -> annotated photo + updated lists out."""
    st = state()
    f = request.files.get("frame")
    if not f:
        return jsonify(error="No frame received"), 400
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(f.read()))).convert("RGB")   # fix phone rotation
    except Exception:
        return jsonify(error="That file is not a readable image."), 400

    st["n"] += 1
    captured_at = datetime.now()               # the 24 h photo clock starts here
    annotated, rows = core.analyze_photo(model, face_db, students, img, captured_at, st["n"], klass=st["klass"])
    st["rows"].extend(rows)
    marked = jpeg_from_bgr(cv2.cvtColor(annotated, cv2.COLOR_RGB2BGR))      # encoded once: sent to the page AND saved
    warning = ""
    if request.form.get("save_photo") == "1":                              # off unless the user turned it on
        try:
            core.save_class_photo(store, st["sid"], st["n"], captured_at, jpeg_from_pil(img), marked)
        except Exception as e:
            warning = "Photo was NOT saved to Supabase."
            print(f"photo upload failed: {e}", flush=True)

    return jsonify(annotated="data:image/jpeg;base64," + base64.b64encode(marked).decode(),
                   faces=len(rows), warning=warning, **snapshot(st))


@app.get("/photos/<name>")
def photo(name):
    """Serve a stored class photo - only to the session that took it, and only for 24 h."""
    data = core.photo_bytes(store, name, state()["sid"])
    if not data:
        return Response("Photo not found or already deleted (photos are kept for 36 hours).", status=404)
    resp = Response(data, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@app.post("/api/photos/delete")
def delete_photos():
    st = state()
    core.delete_session_photos(store, st["sid"])
    return jsonify(snapshot(st))


@app.post("/api/clear")
def clear():
    """New class: forget the attendance (the chosen dept / division / batch stays). The photo counter keeps counting (so photo numbers stay unique) and
    saved photos are NOT touched - they still expire 24 h after capture, or use 'Delete saved photos now'."""
    st = state()
    st["rows"].clear()
    st["marks"].clear()
    st["skipped"].clear()
    return jsonify(snapshot(st))


@app.post("/api/outside")
def outside():
    """BLUE list: the user adds an other-class student to this attendance, or chooses not to."""
    st, body = state(), request.get_json(silent=True) or {}
    prn, action = str(body.get("prn", "")).strip(), str(body.get("action", ""))
    identified = {r["PRN"] for r in st["rows"] if r["Status"] == "Present"}
    if prn not in identified or core._in_class(students.get(prn, {}), st["klass"]) or not core.class_chosen(st["klass"]):
        return _fail("That student is not waiting in the blue list.")
    if action == "add":
        st["skipped"].discard(prn)
        st["marks"][prn] = {"kind": "added", "by": _by(body) or "the user", "time": _now()}
    elif action == "skip":
        st["marks"].pop(prn, None)
        st["skipped"].add(prn)
    else:
        return _fail("Unknown action.")
    return jsonify(snapshot(st))


@app.post("/api/confirm_face")
def confirm_face():
    """YELLOW list: the faculty says who an unidentified face is, with a reason. The student becomes present."""
    st, body = state(), request.get_json(silent=True) or {}
    by, reason = _by(body), _reason(body.get("reason"))
    uid, prn = str(body.get("face_uid", "")), str(body.get("prn", "")).strip()
    if not by:
        return _fail(NEED_FACULTY)
    if not reason:
        return _fail(REASON_HELP)
    lists = current_lists(st)
    if uid not in {i["uid"] for i in lists["unidentified"]}:
        return _fail("That face is no longer in the yellow list.")
    if prn not in {i["prn"] for i in lists["absent"]}:
        return _fail("Choose a student of this class who is still marked absent.")
    st["marks"][prn] = {"kind": "face", "by": by, "time": _now(), "reason": reason, "face_uid": uid}
    return jsonify(snapshot(st))


def _proof_type(data):
    """(extension, MIME type) judged by the file's first bytes, not by its name."""
    for start, ext, mime in ((b"%PDF", "pdf", "application/pdf"), (b"\xff\xd8\xff", "jpg", "image/jpeg"),
                             (b"\x89PNG", "png", "image/png"), (b"RIFF", "webp", "image/webp")):
        if data.startswith(start) and (ext != "webp" or data[8:12] == b"WEBP"):
            return ext, mime
    return None


@app.post("/api/od")
def official_duty():
    """RED list: the faculty records that a student is away on official duty. A type of duty and a reason are required."""
    st, form = state(), request.form
    by, reason, category = _by(form), _reason(form.get("reason")), form.get("category", "")
    prn = form.get("prn", "").strip()
    if not by:
        return _fail(NEED_FACULTY)
    if category not in OD_CATEGORIES:
        return _fail("Choose the type of duty: " + ", ".join(OD_CATEGORIES) + ".")
    if not reason:
        return _fail(REASON_HELP)
    if prn not in {i["prn"] for i in current_lists(st)["absent"]}:
        return _fail("Choose a student of this class who is still marked absent.")
    upload = request.files.get("proof")
    data = upload.read(PROOF_MAX_BYTES + 1) if upload else b""
    kind = _proof_type(data)
    if not kind or len(data) > PROOF_MAX_BYTES:
        return _fail("Attach the proof as a PDF, JPG, PNG or WEBP of at most 5 MB.")
    st["marks"][prn] = {"kind": "od", "by": by, "time": _now(), "reason": reason, "category": category,
                        "proof": (*kind, data)}
    return jsonify(snapshot(st))


@app.post("/api/undo")
def undo():
    """Take back a faculty decision (confirmation, official duty, added student) or restore a skipped student."""
    st, body = state(), request.get_json(silent=True) or {}
    prn = str(body.get("prn", "")).strip()
    st["marks"].pop(prn, None)
    st["skipped"].discard(prn)
    return jsonify(snapshot(st))
