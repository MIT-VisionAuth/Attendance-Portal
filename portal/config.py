"""Settings and the Flask application."""
import os
import secrets
import tomllib
from datetime import timedelta
from flask import Flask, abort, send_from_directory
from urllib.parse import urlsplit
from vision.settings import CONFIG, path



PURGE_EVERY_SECONDS = 15 * 60
# Where the "Dashboard" link in the side bar goes
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", CONFIG["dashboard_url"])
_u = urlsplit(DASHBOARD_URL)
DASHBOARD_ORIGINS = sorted({f"{_u.scheme}://{_u.netloc}", f"{_u.scheme}://{_u.netloc.replace('127.0.0.1', 'localhost')}"})
DASHBOARD_ORIGINS = sorted(set(DASHBOARD_ORIGINS) | set(CONFIG.get("extra_dashboard_origins", [])))
# Set REQUIRE_LOGIN=1 when deployed: then only a signed-in faculty (from the dashboard) can use the portal
REQUIRE_LOGIN = os.environ.get("REQUIRE_LOGIN") == "1"

try:
    SECRETS = tomllib.loads((path("secrets_file")).read_text(encoding="utf-8"))
except FileNotFoundError:
    SECRETS = {}


def load_secret_key():
    """Key that signs the session cookie, kept in a file so a restart keeps sessions."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    key_file = path("secret_key_file")
    try:
        if key_file.exists():
            if key_file.read_text().strip():            # an empty file gets a new key
                return key_file.read_text().strip()
        key = secrets.token_hex(32)
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(key)
        return key
    except OSError:
        return secrets.token_hex(32)


app = Flask(__name__, template_folder=str(path("templates")), static_folder=None)
app.secret_key = load_secret_key()
app.permanent_session_lifetime = timedelta(days=2)


@app.get("/static/<path:filename>", endpoint="static")
def assets(filename):
    """Only css/ and js/ are public; the rest of the project (secrets, code) is never served."""
    folder, _, name = filename.partition("/")
    if folder not in ("css", "js"):
        abort(404)
    return send_from_directory(path(folder), name)


@app.context_processor
def shared_links():
    return {"dashboard_url": DASHBOARD_URL, "dashboard_origins": DASHBOARD_ORIGINS}


@app.after_request
def only_dashboard_may_frame(response):
    response.headers["Content-Security-Policy"] = "frame-ancestors 'self' " + " ".join(DASHBOARD_ORIGINS)
    return response
