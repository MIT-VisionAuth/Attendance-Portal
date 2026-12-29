"""Everything stored in Supabase."""
import json
import numpy as np
import re
import requests
import time
from datetime import datetime
from vision.settings import PHOTO_BUCKET, PROOF_BUCKET, PHOTO_TTL_SECONDS, TIME_FMT




class Supabase:
    def __init__(self, url, key):
        if not (url and key):
            raise RuntimeError("Add url and secret_key under [supabase] in config/secrets.toml")
        self.url = url.rstrip("/")
        self.headers = {"apikey": key}
        if key.startswith("eyJ"):                       # old-style service_role key
            self.headers["Authorization"] = "Bearer " + key

    def call(self, method, path, headers=None, **kw):
        r = requests.request(method, self.url + path, headers={**self.headers, **(headers or {})}, timeout=60, **kw)
        if r.status_code >= 300:
            raise RuntimeError(f"Supabase {path.split('?')[0]} failed ({r.status_code}): {r.text[:200]}")
        return r

    def all_rows(self, method, path, **kw):
        rows = []
        while True:
            chunk = self.call(method, path, params={"limit": 500, "offset": len(rows), **kw.get("params", {})},
                              json=kw.get("json")).json()
            if not chunk:
                return rows
            rows += chunk

    # ---- data
    def table(self, name, order, select="*", **filters):
        return self.all_rows("GET", f"/rest/v1/{name}", params={"select": select, "order": order, **filters})

    def rpc(self, function, args):
        return self.call("POST", f"/rest/v1/rpc/{function}", json=args).json()

    def embeddings(self, model_tag):
        rows = self.all_rows("POST", "/rest/v1/rpc/export_embeddings", json={"p_model": model_tag})
        if not rows:
            raise RuntimeError(f"No embeddings in Supabase for {model_tag}. Run notebook 02 first.")
        vec = [json.loads(r["embedding"]) if isinstance(r["embedding"], str) else r["embedding"] for r in rows]
        return np.asarray(vec, dtype=np.float32), np.asarray([str(r["prn"]) for r in rows])

    # ---- storage
    def upload(self, name, data):
        self.call("POST", f"/storage/v1/object/{PHOTO_BUCKET}/{name}", data=data,
                  headers={"Content-Type": "image/jpeg"})

    def download(self, name):
        return self.call("GET", f"/storage/v1/object/{PHOTO_BUCKET}/{name}").content

    def upload_proof(self, name, data, mime):
        self.call("POST", f"/storage/v1/object/{PROOF_BUCKET}/{name}", data=data,
                  headers={"Content-Type": mime, "x-upsert": "true"})

    def names(self):
        found = []
        while True:
            chunk = self.call("POST", f"/storage/v1/object/list/{PHOTO_BUCKET}",
                              json={"prefix": "", "limit": 1000, "offset": len(found)}).json()
            if not chunk:
                return [i["name"] for i in found]
            found += chunk

    def delete(self, names):
        for i in range(0, len(names), 100):
            self.call("DELETE", f"/storage/v1/object/{PHOTO_BUCKET}", json={"prefixes": names[i:i + 100]})


# dept_code -> the short name shown on the page
SHORT = {"0103": "CIVIL", "0104": "CSE", "0105": "CHEM", "0106": "EEE", "0107": "EnTC", "0108": "IT",
         "0109": "MECH", "0110": "CSE(SE)", "0111": "CSE(AIML)", "0112": "CSE(DS)"}


def load_directory(store):
    depts = {d["dept_code"]: d for d in store.table("departments", "dept_code")}
    short = {c: SHORT.get(c, d["dept_slug"].upper()) for c, d in depts.items()}
    divisions = store.table("divisions", "dept_code,year_of_study,division")
    tree = {}
    for d in divisions:
        code = d["dept_code"]
        dept = tree.setdefault(short[code], {"name": depts[code]["dept_name"], "code": code, "years": {}})
        year = dept["years"].setdefault(d["year_of_study"], {"label": d["year_of_study"], "divisions": {}})
        year["divisions"][d["division"]] = sorted(d["batches"])
    order = ["FY", "SY", "TY", "LY"]
    for dept in tree.values():
        dept["years"] = dict(sorted(dept["years"].items(), key=lambda kv: order.index(kv[0])))

    students = {str(s["prn"]): {"name": s["full_name"], "dept": short[s["dept_code"]], "dept_code": short[s["dept_code"]],
                                "year_key": s["year_of_study"], "division": s["division"], "batch": s["batch"]}
                for s in store.table("students", "prn")}
    faculty = store.table("faculty", "full_name")
    subjects = [s for s in store.table("subjects", "subject_code") if s.get("is_active", True)]
    return tree, students, faculty, subjects, divisions


_PHOTO_RE = re.compile(r"^(\d{10})_([0-9a-f]{16})_(\d{3})_(original|marked)\.jpg$")
_cache = {"at": 0.0, "names": []}                   # listing is reused for 30 s so auto-scan stays quick


def _photos(store, fresh=False):
    if fresh or time.time() - _cache["at"] > 30:
        _cache.update(names=store.names(), at=time.time())
    for name in _cache["names"]:
        m = _PHOTO_RE.match(name)
        if m:
            yield name, int(m[1]), m[2], int(m[3]), m[4]


def save_class_photo(store, sid, capture_no, captured_at, original_jpeg, marked_jpeg):
    stem = f"{int(captured_at.timestamp())}_{sid}_{capture_no:03d}"
    try:
        store.upload(f"{stem}_original.jpg", original_jpeg)
        store.upload(f"{stem}_marked.jpg", marked_jpeg)
    finally:
        _cache["at"] = 0


def _delete(store, names):
    if names:
        store.delete(names)
        _cache["at"] = 0
    return len(names)


def purge_expired_photos(store, now=None, ttl=PHOTO_TTL_SECONDS):
    now = now or time.time()
    return _delete(store, [n for n, ts, *_ in _photos(store, True) if now - ts >= ttl])


def delete_session_photos(store, sid):
    return _delete(store, [n for n, _, s, _, _ in _photos(store, True) if s == sid])


def list_saved_photos(store, sid, now=None, ttl=PHOTO_TTL_SECONDS):
    now, found = now or time.time(), {}
    for name, ts, s, n, kind in _photos(store):
        if s == sid and now - ts < ttl:
            item = found.setdefault(n, {"capture": n, "captured_at": datetime.fromtimestamp(ts).strftime(TIME_FMT),
                                        "expires_in": int(ts + ttl - now), "files": {}})
            item["files"][kind] = name
    return [found[n] for n in sorted(found)]


def photo_bytes(store, name, sid, now=None, ttl=PHOTO_TTL_SECONDS):
    """The photo, only if the name is valid, belongs to this session and has not expired."""
    m = _PHOTO_RE.match(name or "")
    if not (m and m[2] == sid and (now or time.time()) - int(m[1]) < ttl):
        return None
    try:
        return store.download(name)
    except RuntimeError:
        return None
