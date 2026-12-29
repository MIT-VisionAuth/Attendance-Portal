"""Recognition, liveness check and photo annotation."""
import cv2
import numpy as np
import onnxruntime as ort
import os
from PIL import ImageOps
from vision.attendance import _in_class, class_chosen, clean_prn
from vision.settings import CONFIG, FACE_MODEL_DIR, FACE_MODEL_NAME, LIVENESS_MODEL_PATH, BLUE_BGR, GREEN_BGR, TIME_FMT, YELLOW_BGR


# ============================================================== 2. face model + matching
def load_face_db(store):
    """-> (embeddings [N,512] from Supabase, PRN of each row, config with threshold/margin)."""
    config = CONFIG
    embeddings, labels = store.embeddings(config.get("embed_model", "buffalo_l-arcface-512-flipped"))
    return embeddings, labels, config


def load_model(det_size=(640, 640)):
    """Load InsightFace (face detector + ArcFace recogniser). Uses the GPU when onnxruntime can see one."""
    if not os.environ.get("VISIONAUTH_SKIP_TORCH"):   # importing torch is slow; set the variable to skip it on CPU
        try:
            import torch  # noqa: F401  (loaded first so onnxruntime finds PyTorch's CUDA/cuDNN DLLs)
        except Exception:
            pass
    import onnxruntime as ort
    from insightface.app import FaceAnalysis

    available = ort.get_available_providers()
    # GPU first when present, else CPU. The list order is the priority order.
    providers = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in available]
    model = FaceAnalysis(name=FACE_MODEL_NAME, root=str(FACE_MODEL_DIR.parent.parent),
                         allowed_modules=["detection", "recognition"], providers=providers)
    # ctx_id 0 = first GPU, -1 = CPU; det_size = the size photos are resized to for detection
    model.prepare(ctx_id=0 if "CUDAExecutionProvider" in providers else -1, det_size=det_size)
    return model


def display_confidence(sim, threshold, ceiling=0.75):
    """Raw cosine similarity -> friendlier 0-100 'match score' for screens and sheets.

    Why: for the SAME person, ArcFace similarity in a classroom photo is normally 0.45-0.70 and almost never
    reaches 0.9, so showing similarity x 100 made correct matches look weak ("never above 70%").
    Mapping: 0 -> 0 %, the accept threshold -> 60 %, `ceiling` or higher -> 100 %.
    It is a display score, not a probability. Matching itself still uses the raw similarity."""
    sim = float(sim)
    if sim <= 0:
        return 0.0
    if sim < threshold:                            # below the accept line: scale 0..threshold onto 0..60 %
        return round(60 * sim / threshold, 1)
    # at/above the line: scale threshold..ceiling onto 60..100 % (max(...) avoids dividing by zero)
    return round(min(100.0, 60 + 40 * (sim - threshold) / max(ceiling - threshold, 1e-6)), 1)


def identify(sims, db_labels, threshold, margin):
    """Decide who one face is. `sims` = its similarity to every stored embedding.
    Returns (accepted PRN or None, best similarity, closest PRN even when rejected).
    Accepted only if the best score passes the threshold AND beats the best OTHER student by `margin`."""
    i = int(sims.argmax())                         # index of the most similar stored face
    closest, best = clean_prn(db_labels[i]), float(sims[i])
    others = sims[db_labels != db_labels[i]]       # scores of every OTHER student (same student's extra photos excluded)
    second = float(others.max()) if others.size else -1.0   # -1 = nobody else enrolled, margin check always passes
    # The margin rule stops a face that looks equally like two students from being given to either
    accepted = best >= threshold and (best - second) >= margin
    return (closest if accepted else None), best, closest


THRESHOLD = float(os.environ.get("LIVENESS_THRESHOLD", "0.5"))      # higher = stricter
MIN_FACE = int(os.environ.get("LIVENESS_MIN_FACE", "64"))           # pixels; smaller faces cannot be judged
SIZE, EXPAND = 128, 1.5

# Loaded at start-up: a missing model stops the portal instead of silently skipping the check
_session = ort.InferenceSession(str(LIVENESS_MODEL_PATH), providers=["CPUExecutionProvider"])


def check_live(rgb, box):
    """rgb: full-resolution photo, box: (x1, y1, x2, y2). -> "" if live, otherwise why it was rejected."""
    x1, y1, x2, y2 = box
    side = max(x2 - x1, y2 - y1)
    if side < MIN_FACE:
        return "Face too small to check that it is live. Move the camera closer."
    size = int(side * EXPAND)
    left, top = int((x1 + x2) / 2 - size / 2), int((y1 + y2) / 2 - size / 2)
    h, w = rgb.shape[:2]
    part = rgb[max(0, top):min(h, top + size), max(0, left):min(w, left + size)]
    if not part.size:
        return "Face is outside the picture."
    part = cv2.copyMakeBorder(part, max(0, -top), max(0, top + size - h), max(0, -left), max(0, left + size - w),
                              cv2.BORDER_REFLECT_101)
    part = cv2.resize(part, (SIZE, SIZE), interpolation=cv2.INTER_AREA if size > SIZE else cv2.INTER_LANCZOS4)
    batch = part.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    real, spoof = _session.run(None, {_session.get_inputs()[0].name: batch})[0][0]
    p = min(max(THRESHOLD, 1e-6), 1 - 1e-6)
    return "" if real - spoof >= np.log(p / (1 - p)) else "Possible photo or screen, not a live face."


# ---------------------------------------------------------------- face boxes + name tags
# Every face gets a box, then every name tag is placed AFTER all boxes exist. A tag is put right above its face, else
# below it, else (crowded class) inside the bottom of its own box; its text shrinks / is shortened until it fits.
# Rules that always hold: a tag never leaves the picture, never covers another tag, and never covers another face's
# box (unless the class is so crowded that the tag has to go inside its own box). Boxes are kept fully inside the
# picture too, so no border line is cut off at the edge.
TAG_FONT = cv2.FONT_HERSHEY_SIMPLEX


def _tag_size(text, scale, thick):
    """(tag width, tag height, text baseline, text thickness, padding) for this text at this font scale."""
    tag_thick = 1 if scale < 0.8 else max(1, thick - 1)
    (tw, th), base = cv2.getTextSize(text, TAG_FONT, scale, tag_thick)
    pad = max(2, int(round(3 * scale)) + 1)
    return tw + 2 * pad, th + base + 2 * pad, base, tag_thick, pad


def _overlap(a, b, gap=0):
    """True if rectangles a and b (x1, y1, x2, y2) overlap or come closer than `gap` pixels."""
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1])


def _tag_candidates(box, bw, bh, w, h, gap):
    """Rectangles to try for a tag of size bw x bh next to a face box: above it first, then below it, each aligned
    left / right / centred / shifted sideways. Every candidate is moved into the picture."""
    x1, y1, x2, y2 = box
    xs = (x1, x2 - bw, (x1 + x2 - bw) // 2, x1 - bw // 2, x2 - bw // 2)
    out = []
    for y in (y1 - bh - gap, y2 + gap):
        for x in xs:
            rx, ry = max(0, min(x, w - bw - 1)), max(0, min(y, h - bh - 1))
            out.append((rx, ry, rx + bw, ry + bh))
    return out


def _place_tags(items, w, h, scale, thick):
    """Decide where every name tag goes. items = [{"box": (x1, y1, x2, y2), "color": BGR, "texts": [long, medium, short]}].
    Returns one dict per item, same order: {"rect", "text", "scale", "thick", "pad", "base", "color"}."""
    boxes = [it["box"] for it in items]
    gap = thick + 1
    taken, placed = [], [None] * len(items)           # tags already placed / the result
    by_size = sorted(range(len(items)), key=lambda i: -(boxes[i][2] - boxes[i][0]) * (boxes[i][3] - boxes[i][1]))
    for i in by_size:                                 # big (close) faces choose first
        x1, y1, x2, y2 = boxes[i]
        fw = max(x2 - x1, 1)
        s0 = min(scale, max(0.4, fw / 190))           # text about as wide as the face
        texts = items[i]["texts"]
        others = [b for j, b in enumerate(boxes) if j != i]
        choice = None
        # 1) next to the face: long text, then smaller, then the shorter texts
        for t_idx, s in ((0, s0), (0, max(0.32, s0 * 0.8)), (1, max(0.32, s0 * 0.8)), (2, max(0.3, s0 * 0.7))):
            text = texts[min(t_idx, len(texts) - 1)]
            bw, bh, base, tt, pad = _tag_size(text, s, thick)
            for rect in _tag_candidates(boxes[i], bw, bh, w, h, gap):
                if _overlap(rect, boxes[i], gap) or any(_overlap(rect, o, gap) for o in others) \
                        or any(_overlap(rect, t, 1) for t in taken):
                    continue
                choice = (rect, text, s, tt, pad, base)
                break
            if choice:
                break
        # 2) crowded: inside the bottom (or top) of its own box, shrunk to the face width
        if choice is None:
            text, s = texts[-1], max(0.28, s0 * 0.7)
            bw, bh, base, tt, pad = _tag_size(text, s, thick)
            while bw > fw - 2 * thick and s > 0.28:
                s = max(0.28, s - 0.04)
                bw, bh, base, tt, pad = _tag_size(text, s, thick)
            rx = max(0, min(x1 + thick + max(0, (fw - bw) // 2), w - bw - 1))
            spots = [(rx, max(0, min(y2 - thick - bh, h - bh - 1))), (rx, max(0, min(y1 + thick, h - bh - 1)))]
            rects = [(x, y, x + bw, y + bh) for x, y in spots]
            rect = next((r for r in rects if not any(_overlap(r, t, 1) for t in taken)), rects[0])
            choice = (rect, text, s, tt, pad, base)
        rect, text, s, tt, pad, base = choice
        taken.append(rect)
        placed[i] = {"rect": rect, "text": text, "scale": s, "thick": tt, "pad": pad, "base": base, "color": items[i]["color"]}
    return placed


def _draw_annotations(img, items, scale, thick):
    """Draw every face box, then every name tag (see _place_tags for the placement rules)."""
    h, w = img.shape[:2]
    for it in items:
        x1, y1, x2, y2 = it["box"]
        cv2.rectangle(img, (x1, y1), (x2, y2), it["color"], thick)
    for tag in _place_tags(items, w, h, scale, thick):
        x1, y1, x2, y2 = tag["rect"]
        cv2.rectangle(img, (x1, y1), (x2, y2), tag["color"], -1)
        ink = (0, 0, 0) if tag["color"] == YELLOW_BGR else (255, 255, 255)     # dark text on yellow, white on the others
        cv2.putText(img, tag["text"], (x1 + tag["pad"], y2 - tag["pad"] - tag["base"]), TAG_FONT, tag["scale"], ink,
                    tag["thick"], cv2.LINE_AA)


def analyze_photo(model, face_db, students, pil_img, captured_at, capture_no, min_det_score=0.5, klass=None):
    """Recognise every face in ONE photo.
    Returns (annotated RGB image, one row dict per face). Box colours: GREEN = identified student of the selected
    class, BLUE = identified but from another division / batch, YELLOW = not identified (labelled F1, F2...)."""
    db_emb, db_labels, cfg = face_db
    threshold, margin = cfg["threshold"], cfg["margin"]

    img = ImageOps.exif_transpose(pil_img).convert("RGB")     # phone photos carry a rotation flag
    full = np.array(img)                                      # liveness is judged on the full-resolution photo
    img.thumbnail((1280, 1280))                               # big photos: detection does not need more pixels
    bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    scale, thick = max(0.5, w / 1100), max(2, int(w / 500))
    stamp = captured_at.strftime(TIME_FMT)

    faces = [f for f in model.get(bgr) if f.det_score >= min_det_score]   # drop weak detections (posters, blur)
    rows = []                                      # one dict per face; "_"-prefixed keys are private, never logged
    items = []                                     # one entry per face for drawing: box, colour, tag texts
    if faces:
        # ONE matrix product scores every face against the whole database: shape (stored embeddings, faces)
        sims = db_emb @ np.stack([f.normed_embedding for f in faces]).T.astype("float32")
        unknown_no = 0
        for k, face in enumerate(faces):
            prn, sim, closest = identify(sims[:, k], db_labels, threshold, margin)
            pct = display_confidence(sim, threshold)
            base = {"Capture": capture_no, "Captured at": stamp, "Confidence %": pct, "Similarity": round(sim, 3)}
            ratio = full.shape[1] / w
            fake = check_live(full, [int(v * ratio) for v in face.bbox])
            if prn and not fake:                                             # ---- identified and live
                info = students.get(prn, {})
                row = {**base, "Face": "", "PRN": prn, "Name": info.get("name") or prn,
                       "Batch": info.get("batch", ""), "Dept": info.get("dept", ""),
                       "Closest match": "", "Status": "Present"}
                other_class = class_chosen(klass) and not _in_class(info, klass)
                name = row["Name"].encode("ascii", "ignore").decode().strip() or prn
                texts = [f"{name} {pct:.0f}%", f"{name.split()[0]} {pct:.0f}%", f"{pct:.0f}%"]     # long -> short, for crowded photos
                color = BLUE_BGR if other_class else GREEN_BGR               # BLUE: not a student of this class
            else:                                                            # ---- YELLOW: not identified or not live
                closest = closest if not prn else prn
                unknown_no += 1
                c_info = students.get(closest, {})
                row = {**base, "Face": unknown_no, "PRN": "", "Name": "Unknown", "Batch": "", "Dept": "",
                       "Closest match": f"{c_info.get('name') or closest} ({closest})", "Status": "Unknown",
                       "_closest": closest, "_fake": fake}
                label = f"NOT LIVE F{unknown_no}" if fake else f"Unidentified F{unknown_no}"
                texts, color = [label, f"F{unknown_no}", f"F{unknown_no}"], (0, 100, 255) if fake else YELLOW_BGR
            # The embedding stays in memory only (never written to the log). It lets us later tell whether a
            # yellow face is the same person as another yellow face, or as someone identified in a later photo.
            row["_emb"] = np.array(face.normed_embedding, dtype=np.float32)
            rows.append(row)

            x1, y1, x2, y2 = (int(v) for v in face.bbox)
            x1, y1 = max(thick, x1), max(thick, y1)                                       # box (with its border line) stays
            x2, y2 = max(x1 + 2, min(w - 1 - thick, x2)), max(y1 + 2, min(h - 1 - thick, y2))   # fully inside the frame
            # Where the face is (centre x, centre y, width) as fractions of the photo width. Memory only, never logged.
            # It helps tell whether an unclear face and a clear face in another photo are the same seat / person.
            row["_box"] = ((x1 + x2) / 2 / w, (y1 + y2) / 2 / w, max(x2 - x1, 1) / w)
            items.append({"box": (x1, y1, x2, y2), "color": color, "texts": texts})
        _draw_annotations(bgr, items, scale, thick)      # all boxes first, then name tags that never collide
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), rows
