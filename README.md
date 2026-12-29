# VisionAuth attendance portal

1. Put your `buffalo_l` folder in `models/`, and fill `config/secrets.toml`.
2. Run `requirement.bat` once (Python 3.12), then `start.bat`.
3. Open it from the faculty dashboard, or http://127.0.0.1:8000 for testing.

| Folder | Work |
|---|---|
| `portal/` | web app: settings, pages, scanning, saving |
| `vision/` | faces and liveness, attendance rules, reports, Supabase |
| `templates/`, `css/`, `js/` | the page |
| `models/` | face model and liveness model |

Subjects and teaching assignments come from Supabase (added by the HOD). Set `REQUIRE_LOGIN=1` when deployed.
All paths and bucket names are in `config.json`. Class photos are kept 36 hours (`class-photos`); official-duty proofs
are uploaded to `od-proofs` when attendance is saved, and kept. `02_Update_Face_Database.ipynb` updates the face embeddings.
