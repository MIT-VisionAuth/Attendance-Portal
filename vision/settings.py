"""Shared constants: statuses, colours, limits."""
import json
from pathlib import Path


# ============================================================== constants
TIME_FMT = "%d-%m-%Y; %H:%M"          # dd-mm-yyyy; hh:mm (24 hours)


LOG_FIELDS = ["Capture", "Captured at", "Face", "PRN", "Name", "Batch", "Dept",
              "Confidence %", "Similarity", "Closest match", "Status"]


# Attendance states. These exact words appear in the Excel sheet.
STATUS_PRESENT = "Present (identified)"


STATUS_CONFIRMED = "Present (confirmed by faculty)"


STATUS_ADDED = "Present (added from another class)"


STATUS_OD = "On official duty"


STATUS_UNIDENTIFIED = "In photo, not identified"


STATUS_OUTSIDE = "Other class (not added yet)"


STATUS_ABSENT = "Not in photo (absent)"


# One list per colour, in the order they appear in the page and in the sheet
LIST_ORDER = [("present", STATUS_PRESENT), ("official", STATUS_OD), ("unidentified", STATUS_UNIDENTIFIED),
              ("outside", STATUS_OUTSIDE), ("absent", STATUS_ABSENT)]


# Excel / e-mail colours per list: (background, text), hex RGB
COLORS = {
    STATUS_PRESENT: ("C6EFCE", "006100"),        # green
    STATUS_OD: ("E4DFEC", "3F3151"),             # purple
    STATUS_UNIDENTIFIED: ("FFEB9C", "7F6000"),   # yellow
    STATUS_OUTSIDE: ("DDEBF7", "1F4E78"),        # blue
    STATUS_ABSENT: ("FFC7CE", "9C0006"),         # red
}


# Face-box colours for OpenCV (blue, green, red order)
GREEN_BGR, YELLOW_BGR, BLUE_BGR = (0, 170, 0), (0, 200, 255), (230, 120, 0)


# ---- Direct Second Year (DSY / diploma) students
# They join in 2nd year, so they are one year AHEAD of a regular student with the same admission year
# (PRN starting 2025: a regular student is SY in 2026-27, a DSY student is TY).
# A student is treated as DSY when EITHER of these is true (the sheet column wins if it is filled):
#   1. the sheet has an Admission / Category / Entry column whose text contains one of _DSY_WORDS
#   2. digits 5-6 of the PRN are in DSY_PRN_CODES (e.g. 202502110002 -> "02").
#      ASSUMPTION taken from one example PRN: CHANGE THIS SET if your college numbers DSY differently.


# Matched against the column text after _norm() (lower case, letters+digits only), e.g. "Direct 2nd Year" -> "direct2ndyear"


PHOTO_TTL_SECONDS = 36 * 60 * 60      # saved class photos live 36 h, counted from the moment of capture


# ---- Linking an unclear (YELLOW) face to a student who was identified clearly in ANOTHER photo of the same session.
# A yellow face is dropped from the yellow list when it is linked to such a student. "evidence" is the best of:
#   - how much the face looks like the student's face in the other photo, and
#   - how much it looks like the student's enrolled photos (only when she is its closest match).
# The face is linked when evidence >= threshold x ratio. The ratio can be read off the match score shown on the page
# (below the accept line the page shows 60 x similarity / threshold):  0.75 = match score 45%,  0.60 = match score 36%.
LINK_RATIO = 0.75               # clearly enough like her: linked wherever the face is


LINK_RATIO_SAME_PLACE = 0.60    # a weaker likeness is accepted when the face is also at about the same spot in both photos


POSITION_MAX_SHIFT = 1.5        # "same spot" = face centres less than this many face-widths apart (fixed camera, seated class)


# ---- every path and bucket name comes from config.json in the project root
BASE = Path(__file__).resolve().parent.parent
CONFIG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))


def path(name):
    return BASE / CONFIG["paths"][name]                 # an absolute path in config.json also works


FACE_MODEL_DIR = path("face_model")                     # InsightFace needs <any folder>/models/<name>
if FACE_MODEL_DIR.parent.name != "models":
    raise RuntimeError("config.json: paths.face_model must be a folder inside a folder named 'models'")
FACE_MODEL_NAME = FACE_MODEL_DIR.name
LIVENESS_MODEL_PATH = path("liveness_model")
PHOTO_BUCKET = CONFIG["supabase_buckets"]["class_photos"]
PROOF_BUCKET = CONFIG["supabase_buckets"]["od_proofs"]
PROOF_MAX_BYTES = 5 * 1024 * 1024
