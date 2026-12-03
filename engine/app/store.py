"""Almacenamiento local del MVP (archivos JSON en engine/storage/).

Cuando conecten Supabase, esto se reemplaza por tablas (ver supabase/migrations).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
from pathlib import Path

ROOT = Path(os.environ.get("MONTHLY_STORAGE", Path(__file__).resolve().parent.parent / "storage"))
SEED = Path(__file__).resolve().parent.parent / "seed"
_lock = threading.Lock()


def _read(p: Path, default):
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return default


def _write(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


# ------------------------------------------------------------------ empresas
def companies() -> list[dict]:
    custom = ROOT / "companies.json"
    if custom.exists():
        return _read(custom, [])
    return _read(SEED / "companies.json", [])


def company(slug: str) -> dict | None:
    return next((c for c in companies() if c["slug"] == slug), None)


# ---------------------------------------------------------------- workspaces
def ws_dir(ws_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9]{12}", ws_id):
        raise KeyError(ws_id)
    return ROOT / "workspaces" / ws_id


def new_workspace(data: dict) -> dict:
    ws_id = secrets.token_hex(6)
    data = {"id": ws_id, **data}
    _write(ws_dir(ws_id) / "workspace.json", data)
    return data


def get_ws(ws_id: str) -> dict:
    p = ws_dir(ws_id) / "workspace.json"
    if not p.exists():
        raise KeyError(ws_id)
    return _read(p, {})


def save_ws(ws: dict) -> None:
    with _lock:
        _write(ws_dir(ws["id"]) / "workspace.json", ws)


def save_blob(ws_id: str, name: str, data) -> None:
    _write(ws_dir(ws_id) / f"{name}.json", data)


def load_blob(ws_id: str, name: str, default=None):
    return _read(ws_dir(ws_id) / f"{name}.json", default)


def uploads_dir(ws_id: str) -> Path:
    d = ws_dir(ws_id) / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------- memoria de mapeos
def learned_library() -> dict:
    return _read(ROOT / "library_learned.json", {"accounts": [], "groups": []})


def remember_mappings(rows: list[dict]) -> None:
    with _lock:
        lib = learned_library()
        by_code = {a["code"]: a for a in lib["accounts"]}
        for r in rows:
            by_code[r["code"]] = {k: r.get(k, "") for k in ("code", "name", "section", "category", "concept")}
        lib["accounts"] = list(by_code.values())
        _write(ROOT / "library_learned.json", lib)
