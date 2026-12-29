"""Entry point:  python run.py   (or double-click start.bat)"""
import os

from portal.config import app
from portal import actions, pages, records  # noqa: F401  (registers the routes)
from portal.runtime import tick

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 8000))
    tick(f"starting server: open http://localhost:{port}")
    app.run(host=host, port=port)
