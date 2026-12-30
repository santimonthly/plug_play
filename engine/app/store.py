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
# Directorio: si hay SUPABASE_URL y SUPABASE_ANON_KEY, se busca en el directorio unificado (LinkedIn + Base Monthly;
# el DENUE quedó apagado, ver supabase/migrations/0012)
# (funciones directorio_buscar / directorio_empresa). Los perfiles demo del seed
# (p. ej. Grupo Come Verde) siguen disponibles para pruebas.
SB_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SB_KEY = os.environ.get("SUPABASE_ANON_KEY", "")

_LOWER = {"de", "del", "la", "las", "el", "los", "y", "e", "en", "para", "por", "con", "and", "the", "of", "a"}
_SOC = {"SA", "CV", "RL", "SAPI", "SAB", "SC", "AC", "S", "DE", "SOFOM", "ENR", "SAS"}


def nice_name(raw: str) -> str:
    """ACEROS CAMESA SA DE CV -> Aceros Camesa SA de CV (siglas cortas se quedan en mayúscula)."""
    words = (raw or "").split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i > 0 and lw in _LOWER and w.upper() not in ("SA", "CV"):
            out.append(lw)
        elif w.isupper() and (len(w) <= 3 or w in _SOC) and not w.isdigit():
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:].lower())
    return " ".join(out)


def _sb(fn: str, payload: dict) -> list[dict]:
    import httpx

    r = httpx.post(
        f"{SB_URL}/rest/v1/rpc/{fn}",
        json=payload,
        headers={"apikey": SB_KEY, "Authorization": f"Bearer {SB_KEY}", "Content-Type": "application/json"},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def _from_db(r: dict) -> dict:
    return {
        "slug": f"e-{r['id']}",
        "name": nice_name(r.get("nombre") or r.get("razon_social") or ""),
        "legal_name": nice_name(r.get("razon_social") or ""),
        "industry": r.get("industria") or r.get("actividad") or "",
        "activity": r.get("actividad") or "",
        "tag": r.get("tag") or "",
        "emoji": r.get("emoji") or "",
        "sector": r.get("sector") or "",
        "description": r.get("descripcion") or "",       # a qué se dedica, según su sitio web
        "industry_definition": r.get("definicion") or "",
        "size": r.get("tamano") or "",
        "website": (r.get("sitio_web") or "").strip().lower(),
        "logo_domain": r.get("dominio") or "",
        "logo_url": r.get("logo_url") or "",
        "brand": r.get("marca") or "",
        "brand_name": nice_name(r.get("marca") or ""),
        "units": int(r.get("unidades") or 0),
        "city": "",
        "state": "",
        "source": "LinkedIn y Base de empresas Monthly",
    }


def _linkedin(dominio: str) -> dict:
    """Industria, empleados y link de LinkedIn (solo empresas confirmadas por su sitio). Sin la migración 0003, nada."""
    from .industrias_linkedin import empleados, en_espanol

    if not dominio:
        return {}
    try:
        rows = _sb("directorio_linkedin", {"p_dominio": dominio})
    except Exception:
        return {}
    if not rows:
        return {}
    r = rows[0]
    return {
        "linkedin_url": r.get("linkedin_url") or "",
        "linkedin_industry": en_espanol(r.get("linkedin_industria") or ""),
        "linkedin_employees": empleados(r.get("linkedin_empleados") or ""),
        "description_source": r.get("descripcion_fuente") or "",
    }


def seed_companies() -> list[dict]:
    custom = ROOT / "companies.json"
    if custom.exists():
        return _read(custom, [])
    return _read(SEED / "companies.json", [])


def search_companies(q: str, limit: int = 8) -> list[dict]:
    import unicodedata

    def n(x: str) -> str:
        return unicodedata.normalize("NFKD", x or "").encode("ascii", "ignore").decode().lower()

    nq = n(q)
    seed = [c for c in seed_companies() if nq and nq in n(c["name"])]
    if not (SB_URL and SB_KEY):
        return (seed if nq else seed_companies())[:limit]
    if len(nq.strip()) < 2:
        return []
    rows = [_from_db(r) for r in _sb("directorio_buscar", {"q": q, "lim": limit * 3})]
    # Una sola fila por marca (p. ej. "Cemex · 12 unidades"), como en Explee
    # Representante de cada marca: la unidad cuyo nombre empieza con la marca (no "MX-PD-099 Minas")
    rep: dict[str, dict] = {}
    for c in rows:
        b = c["brand"]
        if b and c["units"] > 1:
            starts = n(c["name"]).upper().startswith(b)
            if b not in rep or (starts and not n(rep[b]["name"]).upper().startswith(b)):
                rep[b] = c
    out, seen = [], set()
    for c in rows:
        b = c["brand"]
        if b and c["units"] > 1:
            if b in seen:
                continue
            seen.add(b)
            c = {**rep[b], "grouped": True}
        out.append(c)
    return (seed + out)[:limit]


def brand_units(brand: str, limit: int = 30) -> list[dict]:
    if not (SB_URL and SB_KEY and brand):
        return []
    return [
        {"slug": f"e-{r['id']}", "name": nice_name(r.get("nombre") or ""), "legal_name": nice_name(r.get("razon_social") or ""),
         "activity": r.get("actividad") or "", "size": r.get("tamano") or ""}
        for r in _sb("directorio_unidades", {"p_marca": brand, "lim": limit})
    ]


def companies() -> list[dict]:  # compatibilidad
    return seed_companies()


def company(slug: str) -> dict | None:
    if slug.startswith("e-") and slug[2:].isdigit() and SB_URL and SB_KEY:
        rows = _sb("directorio_empresa", {"empresa_id": int(slug[2:])})
        if not rows:
            return None
        c = _from_db(rows[0])
        c.update(_linkedin(c["logo_domain"]))
        return c
    return next((c for c in seed_companies() if c["slug"] == slug), None)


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
