"""Class rules and attendance lists."""
import numpy as np
import pandas as pd
import re
from vision.settings import LINK_RATIO, LINK_RATIO_SAME_PLACE, LIST_ORDER, LOG_FIELDS, POSITION_MAX_SHIFT, STATUS_ADDED, STATUS_CONFIRMED, STATUS_OD, STATUS_OUTSIDE, STATUS_PRESENT


def clean_prn(value):
    """PRN as plain text: no spaces and no trailing '.0' (Excel/pandas turn numbers into floats)."""
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"\.0$", "", str(value).strip())


# ---------------------------------------------------------------- class selection (dept / year / division / batch)
# The drop-down options come from the data/classes/*.json files (one per department, the same files the
# registration portal uses):
#   {"code": "CSE", "name": "...", "years": {"TY": {"label": "3rd Year (2024-2028)", "divisions": {"A": ["A1", ...]}}}}
# Year is part of the choice because division names repeat across years (SY "A" and TY "A" are different classes).

def _norm(text):
    """Compare-friendly text: lower case, '&' = 'and', only letters and digits ('CSE(AIML)' == 'cse aiml')."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower().replace("&", "and"))


def _natural(text):
    """Sort key so that A2 comes before A10 and CS1 before CS2."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(text))]


# Other ways a year may be written in the student sheet


def class_chosen(klass):
    """True once the class is complete: department, year and division, plus a specific batch for a LAB.
    A THEORY session is the whole division, so it needs no batch."""
    if not (klass and klass.get("dept") and klass.get("year") and klass.get("division")):
        return False                               # something still unselected in the drop-downs
    return klass.get("session", "theory") == "theory" or klass.get("batch") not in ("", "ALL", None)


def class_label(klass):
    """'CSE / TY / Div A / Theory (whole division)' or 'CSE / TY / Div A / Lab / Batch A1' for the Excel header."""
    if not class_chosen(klass):
        return ""
    where = f"{klass['dept']} / {klass['year']} / Div {klass['division']} / "
    return where + ("Theory (whole division)" if klass.get("session", "theory") == "theory" else f"Lab / Batch {klass['batch']}")


def _in_class(info, klass):
    """Does this student belong to the selected class? A student whose year could not be worked out is kept
    (we cannot rule them out); everyone else must match dept, year, division and, in a LAB, the batch.
    In a THEORY session the whole division sits together, so the batch is ignored."""
    if not class_chosen(klass) or info.get("dept_code") != klass["dept"]:
        return False                               # no class selected, or a different department
    # year_key None passes the year test on purpose (unknown year = cannot rule the student out)
    if info.get("year_key") not in (None, klass["year"]) or _norm(info.get("division")) != _norm(klass["division"]):
        return False
    return klass.get("session", "theory") == "theory" or _norm(info.get("batch")) == _norm(klass["batch"])


def class_size(students, klass):
    """How many students of the student list belong to the selected class (0 = nobody is tagged with it)."""
    return sum(_in_class(info, klass) for info in students.values())


# ============================================================== 3. attendance lists (green / yellow / red)
def summarize(rows):
    """(present students table, all detections table, counters). One row per student, first sighting kept."""
    df = pd.DataFrame(rows, columns=LOG_FIELDS)    # extra private keys (_emb...) are dropped here
    rec = df[df["Status"] == "Present"]            # identified faces only
    cols = ["Name", "PRN", "Batch", "Dept", "First captured", "Best confidence %", "Photos"]
    if rec.empty:
        present = pd.DataFrame(columns=cols)
    else:
        present = (rec.groupby("PRN", sort=False)
                   .agg(Name=("Name", "first"), Batch=("Batch", "first"), Dept=("Dept", "first"),
                        first=("Captured at", "first"), best=("Confidence %", "max"), photos=("Capture", "nunique"))
                   .reset_index()
                   .rename(columns={"first": "First captured", "best": "Best confidence %", "photos": "Photos"})[cols])
    stats = {"photos": int(df["Capture"].nunique()), "faces": len(df), "present": len(present),
             "unknown": int((df["Status"] == "Unknown").sum())}
    return present, df, stats


def _same_place(a, b):
    """True when two faces (centre x, centre y, width; see row["_box"]) sit at about the same spot in two photos."""
    if not a or not b:
        return False
    shift = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    return shift <= POSITION_MAX_SHIFT * max(a[2], b[2])


def _linked_to_identified(r, ident, threshold):
    """Is this yellow face (row r) probably a student who was identified clearly in ANOTHER photo?
    `ident` = [(capture no, PRN, embedding, box)] of every identified face of the session.
    Skipped on purpose: a student who is already identified on a different face of THIS same photo (this
    face must then be somebody else, e.g. a look-alike) - so a real second person is never hidden."""
    e, capture = r["_emb"], r["Capture"]
    identified_here = {prn for cap, prn, _, _ in ident if cap == capture}
    for cap, prn, emb, box in ident:
        if cap == capture or prn in identified_here:
            continue
        evidence = float(emb @ e)                       # looks like her face in the other photo
        if prn == r.get("_closest"):                    # her enrolled photos were also this face's closest match
            evidence = max(evidence, float(r["Similarity"]))
        if evidence >= threshold * LINK_RATIO:
            return True
        if evidence >= threshold * LINK_RATIO_SAME_PLACE and _same_place(r.get("_box"), box):
            return True
    return False


def _unidentified_people(rows, threshold):
    """Collapse the 'Unknown' faces of a session into DISTINCT unidentified people.
    - A face that matches someone who WAS identified in another photo is dropped (already green). This covers a
      face that is unclear in one photo and clear in a later one: see _linked_to_identified().
    - Faces that match each other (same person in several photos) become one entry, so auto-scan
      cannot inflate the yellow list."""
    ident_rows = [r for r in rows if r["Status"] == "Present"]
    ident = [(r["Capture"], r["PRN"], r["_emb"], r.get("_box")) for r in ident_rows]
    ident_emb = np.stack([r["_emb"] for r in ident_rows]) if ident_rows else None   # embeddings of everyone identified
    people = []                                    # distinct unidentified people found so far
    for r in rows:
        if r["Status"] != "Unknown":
            continue
        e = r["_emb"]                              # embeddings are unit length, so dot product = cosine similarity
        if ident_emb is not None and float((ident_emb @ e).max()) >= threshold:
            continue                               # actually someone already identified: not a new person
        if ident and _linked_to_identified(r, ident, threshold):
            continue                               # unclear here, but identified clearly in another photo
        for p in people:
            if float(p["emb"] @ e) >= threshold:                 # same person seen again
                if r["Capture"] not in p["photos"]:
                    p["photos"].append(r["Capture"])
                if r["Similarity"] > p["sim"]:                  # keep the best guess of who they are
                    p.update(sim=r["Similarity"], pct=r["Confidence %"], closest=r["Closest match"], closest_prn=r["_closest"])
                break
        else:
            people.append({"emb": e, "fake": r.get("_fake", ""), "photos": [r["Capture"]], "face": r["Face"], "time": r["Captured at"],
                           "sim": r["Similarity"], "pct": r["Confidence %"], "closest": r["Closest match"],
                           "closest_prn": r["_closest"]})
    return people


def _item(prn, info, **extra):
    """One person in a list. `status` = exact words for the Excel sheet, `state` = pending / skipped (blue list),
    `undo` = the faculty's mark can be taken back, `uid` = id of a yellow face."""
    return {"name": info.get("name") or prn, "prn": prn, "dept": info.get("dept", ""), "batch": info.get("batch") or "-",
            "division": info.get("division") or "-", "time": "", "remark": "", "status": "", "state": "",
            "uid": "", "undo": False, "in_class": True, **extra}


def _origin(info):
    """'CSE / TY / Div A / Batch A1': where a student really belongs (used in the blue 'other class' remark)."""
    return (f"{info.get('dept_code') or '?'} / {info.get('year_key') or '?'} / "
            f"Div {info.get('division') or '-'} / Batch {info.get('batch') or '-'}")


def build_lists(rows, students, registered_prns, threshold, klass=None, marks=None, skipped=None):
    """The attendance lists as plain dicts (used by the web page, the Excel sheet and the e-mail):
       present       GREEN   identified in a photo, or confirmed / added by the faculty
       official      PURPLE  on official duty (event, hackathon, conference...) with reason + proof
       unidentified  YELLOW  faces found but not identified (the faculty can confirm who it is)
       outside       BLUE    identified, but NOT a student of the selected class: the user adds them or not
       absent        RED     students of the SELECTED class that are in none of the lists above
    `marks` = {prn: {kind: face|od|added, by, time, reason, ...}} are the faculty's decisions, `skipped` = PRNs
    the user chose not to add.
    Two extra lists are made for the page: `roster` = every student of the selected class in ONE list (each item
    has a `group`: present / official / absent, so before the first scan everybody is 'absent' and turns 'present'
    as faces are recognised), and `other` = people who are counted or flagged but are not in the selected class.
    Nothing is listed until a class is selected."""
    marks, skipped = marks or {}, skipped or set()
    out = {key: [] for key, _ in LIST_ORDER}      # one empty list per colour
    # summarize() gives one row per student (first sighting) for everyone the camera identified
    present_df, _, _ = summarize(rows)
    photo_prns = set(present_df["PRN"])
    chosen = class_chosen(klass)

    for _, p in present_df.iterrows():             # ---- recognised by the camera
        prn = p["PRN"]
        info = students.get(prn, {})
        item = _item(prn, info, name=p["Name"], time=p["First captured"], status=STATUS_PRESENT)
        if chosen and not _in_class(info, klass):
            mark = marks.get(prn)
            if mark and mark["kind"] == "added":   # the user said yes: counts as present
                item.update(status=STATUS_ADDED, undo=True, in_class=False,
                            remark=f"From {_origin(info)}. Added by {mark['by']}.")
                out["present"].append(item)
            else:                                  # BLUE: waiting for the user's decision (or declined)
                item.update(status=STATUS_OUTSIDE, in_class=False, remark=f"Belongs to {_origin(info)}.",
                            state="skipped" if prn in skipped else "pending")
                out["outside"].append(item)
        else:
            out["present"].append(item)

    face_done = {m["face_uid"] for m in marks.values() if m["kind"] == "face"}   # yellow faces already confirmed
    for prn, m in marks.items():                   # ---- decisions made by the faculty
        # skip: already listed from the photo, unknown PRN, or an "added" student (handled in the BLUE loop above)
        if prn in photo_prns or prn not in students or m["kind"] == "added":
            continue
        info = students[prn]
        mine = not chosen or _in_class(info, klass)          # still a student of the selected class?
        if m["kind"] == "face":
            out["present"].append(_item(prn, info, time=m["time"], status=STATUS_CONFIRMED, undo=True, in_class=mine,
                                        remark=f"Confirmed by {m['by']}: {m['reason']} (face {m['face_uid']})"))
        elif m["kind"] == "od":
            out["official"].append(_item(prn, info, time=m["time"], status=STATUS_OD, undo=True, in_class=mine,
                                         remark=f"{m['category']}: {m['reason']}. Approved by {m['by']}."))

    for p in _unidentified_people(rows, threshold):     # ---- YELLOW
        uid = f"P{p['photos'][0]}F{p['face']}"     # id = first photo + face number, e.g. P2F1
        if uid in face_done:                       # the faculty already said who this is
            continue
        also = f" Also seen in photo {', '.join(map(str, p['photos'][1:]))}." if len(p["photos"]) > 1 else ""
        out["unidentified"].append({
            "name": f"Unidentified face F{p['face']} (photo {p['photos'][0]})", "prn": "", "dept": "",
            "batch": "-", "division": "-", "time": p["time"], "status": "", "state": "", "undo": False,
            "uid": uid, "closest_prn": p["closest_prn"],
            "remark": (p["fake"] + " " if p["fake"] else "") + f"Look for F{p['face']} in the marked photo. Closest registered student: "
                      f"{p['closest']}, match score {p['pct']:.0f}%.{also}"})

    accounted = photo_prns | set(marks)            # anyone in a photo or decided by the faculty is not absent
    for prn, info in sorted(students.items()):     # ---- RED
        if prn not in accounted and _in_class(info, klass):
            out["absent"].append(_item(prn, info, remark="" if prn in registered_prns else
                                       "Not in the face database, so the system cannot recognise this student."))

    # ---- for the page: ONE roster of the selected class (sorted by PRN so rows never jump when a status changes),
    #      and the people outside the class listed separately
    out["roster"] = sorted(({**i, "group": g} for g in ("present", "official", "absent") for i in out[g] if i["in_class"]),
                           key=lambda i: _natural(i["prn"]))
    out["other"] = [{**i, "group": g} for g in ("outside", "present", "official") for i in out[g] if not i["in_class"]]
    return out
