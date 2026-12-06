# Spec: src/groundwork/store.py — local storage

```python
DEFAULT_DATA = Path(os.environ.get("GROUNDWORK_DATA", Path.home() / "Groundwork" / "data"))

class Store:
    def __init__(self, data_dir: Path | None = None): ...
```
- `data_dir` defaults to DEFAULT_DATA. Creates data_dir and data_dir/"applications".
- SQLite database at data_dir/"groundwork.db". Open a new `sqlite3.connect(path)` per operation
  (use a context manager and a `threading.Lock` held during every DB operation).
  Tables (create if missing):
  - `applications(id TEXT PRIMARY KEY, created TEXT, updated TEXT, json TEXT)`
  - `model_calls(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, prompt TEXT, prompt_version TEXT,
     model TEXT, input_sha1 TEXT, seconds REAL, ok INTEGER, output TEXT)`
  - `settings(key TEXT PRIMARY KEY, value TEXT)`
- `evidence_path` property -> data_dir / "evidence.json".
- `load_evidence() -> EvidenceFile` — returns `EvidenceFile()` when the file doesn't exist.
- `save_evidence(ev: EvidenceFile) -> None` — if a file already exists copy it to
  "evidence.bak.json" first; write JSON (indent=2, ensure_ascii=False) to a temp file in the same
  folder and `os.replace` it into place.
- `new_id() -> str` — `datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)`.
- `list_applications() -> list[Application]` — newest `created` first.
- `get_application(app_id: str) -> Application | None`
- `save_application(app: Application) -> Application` — sets `app.updated` to now (ISO, seconds),
  upserts, returns app.
- `delete_application(app_id: str) -> bool` — deletes the row (files stay on disk).
- `app_dir(app_id: str) -> Path` — data_dir/"applications"/app_id, created if missing.
- `log_model_call(record: dict) -> None` — inserts into model_calls (missing keys -> None).
- `get_settings() -> Settings` — values stored as JSON under key "settings"; defaults if missing.
- `save_settings(s: Settings) -> None`

Imports: `from groundwork.models import Application, EvidenceFile, Settings`.
Timestamps: `datetime.now().isoformat(timespec="seconds")`.
