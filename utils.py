import json
import re
from datetime import datetime
from pathlib import Path
from threading import Lock

from config import STATE_PATH, UPLOAD_MANIFEST_PATH

_state_lock = Lock()


def normalize_spaces(value):
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def normalize_text(value):
    return normalize_spaces(value).upper()


def safe_filename(name: str) -> str:
    name = Path(name).name
    name = re.sub(r"[^A-Za-z0-9._()\- ]+", "_", name)
    return name.strip() or "upload.xlsx"


def _default_state():
    return {
        "status": "idle",
        "message": "Belum ada data yang diproses.",
        "progress": 0,
        "stage": None,
        "error": None,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def get_state():
    with _state_lock:
        return read_json(STATE_PATH, _default_state())


def set_state(**updates):
    with _state_lock:
        state = read_json(STATE_PATH, _default_state())
        state.update(updates)
        state["updated_at"] = datetime.now().isoformat(timespec="seconds")
        write_json(STATE_PATH, state)
        return state


def get_upload_manifest():
    return read_json(UPLOAD_MANIFEST_PATH, [])


def save_upload_manifest(items):
    write_json(UPLOAD_MANIFEST_PATH, items)
