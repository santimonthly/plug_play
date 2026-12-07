"""API del MVP Monthly plug & play.

Flujo: perfil → reclamar → subir libros → balanza y validación → mapeo → adelanto → pago → plataforma.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

import os
from pathlib import Path

_env = Path(__file__).resolve().parent.parent / ".env"
if _env.exists():
    for _line in _env.read_text(encoding="utf-8").splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, EmailStr

from . import store
from .catalog import CATEGORY_TO_SECTION, CATEGORY_TO_SEGMENT, catalog_dict
from .export import input_csv
from .ledger import merge_ledgers, parse_odoo_ledger, parse_opening_balances
from .mapping import REVIEW_THRESHOLD, load_library, suggest_mapping
from .model import run_model
from .trial_balance import build_trial_balance, trial_balance_from_dict

app = FastAPI(title="Monthly plug & play — motor")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

PRICE_MXN = 4900  # precio de ejemplo para el MVP


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def _ws(ws_id: str) -> dict:
    try:
        return store.get_ws(ws_id)
    except KeyError:
        raise HTTPException(404, "No existe ese espacio de trabajo.")


def _public_ws(ws: dict) -> dict:
    return {k: ws.get(k) for k in ("id", "company_slug", "claimant", "verified", "files", "step", "paid", "created_at", "stats")}


# ------------------------------------------------------------------ empresas
@app.get("/api/companies")
def list_companies(q: str = "", limit: int = 8):
    try:
        items = store.search_companies(q, min(limit, 20))
    except Exception as e:  # Supabase caído o sin red: no tumbar la página
        raise HTTPException(503, f"No pude consultar el directorio: {e}")
    return {"total": len(items), "items": items, "source": "supabase" if store.SB_URL else "seed"}


@app.get("/api/companies/{slug}")
def get_company(slug: str):
    c = store.company(slug)
    if not c:
        raise HTTPException(404, "Empresa no encontrada.")
    return c


@app.get("/api/companies/{slug}/units")
def company_units(slug: str):
    c = store.company(slug)
    if not c:
        raise HTTPException(404, "Empresa no encontrada.")
    return {"brand": c.get("brand_name", ""), "items": store.brand_units(c.get("brand", ""))}


class Claim(BaseModel):
    name: str
    email: EmailStr
    role: str = ""


@app.post("/api/companies/{slug}/claim")
def claim(slug: str, body: Claim):
    c = store.company(slug)
    if not c:
        raise HTTPException(404, "Empresa no encontrada.")
    domain = body.email.split("@")[1].lower()
    site = re.sub(r"^(https?://)?(www\.)?", "", (c.get("website") or "").strip().lower()).split("/")[0]
    verified = bool(site) and (domain == site or domain.endswith("." + site))
    ws = store.new_workspace(
        {
            "company_slug": slug,
            "claimant": body.model_dump(),
            "verified": verified,
            "files": [],
            "step": "subir",
            "paid": False,
            "created_at": _now(),
        }
    )
    return _public_ws(ws)


# --------------------------------------------------------------- workspaces
@app.get("/api/workspaces/{ws_id}")
def get_workspace(ws_id: str):
    ws = _ws(ws_id)
    return {**_public_ws(ws), "company": store.company(ws["company_slug"])}


@app.post("/api/workspaces/{ws_id}/files")
async def upload(ws_id: str, files: list[UploadFile] = File(...), kind: str = Form("mayor")):
    """kind: 'mayor' (libro mayor Odoo) o 'saldos' (saldos iniciales)."""
    ws = _ws(ws_id)
    if kind not in ("mayor", "saldos"):
        raise HTTPException(400, "kind debe ser 'mayor' o 'saldos'.")
    d = store.uploads_dir(ws_id)
    for f in files:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", f.filename or "archivo")
        data = await f.read()
        (d / safe).write_bytes(data)
        ws["files"] = [x for x in ws["files"] if x["name"] != safe] + [
            {"name": safe, "kind": kind, "size": len(data), "uploaded_at": _now()}
        ]
    store.save_ws(ws)
    return _public_ws(ws)


@app.delete("/api/workspaces/{ws_id}/files/{name}")
def delete_file(ws_id: str, name: str):
    ws = _ws(ws_id)
    ws["files"] = [x for x in ws["files"] if x["name"] != name]
    p = store.uploads_dir(ws_id) / name
    if p.exists() and p.parent == store.uploads_dir(ws_id):
        p.unlink()
    ws["step"] = "subir"
    store.save_ws(ws)
    return _public_ws(ws)


def _library() -> dict:
    seed, learned = load_library(), store.learned_library()
    by_code = {a["code"]: a for a in seed["accounts"]}
    by_code.update({a["code"]: a for a in learned["accounts"]})
    return {"accounts": list(by_code.values()), "groups": seed["groups"] + learned.get("groups", [])}


@app.post("/api/workspaces/{ws_id}/process")
def process(ws_id: str):
    """Lee los libros, arma la balanza, valida y propone el mapeo."""
    ws = _ws(ws_id)
    if not any(f["kind"] == "mayor" for f in ws["files"]):
        raise HTTPException(400, "Sube al menos un libro mayor.")
    d = store.uploads_dir(ws_id)
    ledgers, opening, errors = [], {}, []
    for f in ws["files"]:
        data = (d / f["name"]).read_bytes()
        try:
            if f["kind"] == "mayor":
                ledgers.append(parse_odoo_ledger(data, f["name"]))
            else:
                opening.update(parse_opening_balances(data, f["name"]))
        except Exception as e:
            errors.append(f"{f['name']}: {e}")
    if errors:
        raise HTTPException(422, " · ".join(errors))
    led = merge_ledgers(ledgers)
    tb = build_trial_balance(led, opening)
    mapping = suggest_mapping(tb, _library())
    store.save_blob(ws_id, "balanza", tb.to_dict())
    store.save_blob(ws_id, "mapping", mapping)
    ws["step"] = "validacion" if not tb.ok else "mapeo"
    ws["stats"] = {
        "empresa_en_libros": led.company,
        "cuentas": len(tb.accounts),
        "movimientos": sum(a.n_movements for a in led.accounts.values()),
        "meses": tb.months,
        "a_revisar": sum(1 for m in mapping if m["needs_review"]),
        "mapeadas": len(mapping),
    }
    ws.pop("model_ready", None)
    store.save_ws(ws)
    return {"workspace": _public_ws(ws), "checks": [c.__dict__ for c in tb.checks], "ok": tb.ok}


@app.get("/api/workspaces/{ws_id}/balanza")
def get_balanza(ws_id: str):
    _ws(ws_id)
    tb = store.load_blob(ws_id, "balanza")
    if not tb:
        raise HTTPException(404, "Todavía no hay balanza: procesa los libros.")
    return tb


@app.get("/api/catalog")
def get_catalog():
    return {**catalog_dict(), "review_threshold": REVIEW_THRESHOLD}


@app.get("/api/workspaces/{ws_id}/mapping")
def get_mapping(ws_id: str):
    _ws(ws_id)
    return store.load_blob(ws_id, "mapping", [])


class MappingEdit(BaseModel):
    code: str
    category: str
    concept: str = ""


@app.put("/api/workspaces/{ws_id}/mapping")
def put_mapping(ws_id: str, edits: list[MappingEdit]):
    _ws(ws_id)
    mapping = store.load_blob(ws_id, "mapping", [])
    by_code = {m["code"]: m for m in mapping}
    changed = []
    for e in edits:
        m = by_code.get(e.code)
        if not m:
            continue
        if e.category not in CATEGORY_TO_SECTION:
            raise HTTPException(400, f"Categoría desconocida: {e.category}")
        sec = CATEGORY_TO_SECTION[e.category]
        m.update(
            category=e.category,
            section=sec,
            segment=CATEGORY_TO_SEGMENT.get(e.category, ""),
            concept=(e.concept or m.get("concept") or m["name"]) if sec in ("Ingreso", "Costo", "Gasto", "Otras") else "",
            confirmed=True,
            needs_review=False,
            source="cliente",
        )
        changed.append(m)
    store.save_blob(ws_id, "mapping", mapping)
    store.remember_mappings(changed)
    return {"pending": sum(1 for m in mapping if m["needs_review"]), "updated": len(changed)}


def _run(ws_id: str) -> dict:
    tb_d = store.load_blob(ws_id, "balanza")
    if not tb_d:
        raise HTTPException(400, "Procesa los libros primero.")
    if not tb_d["ok"]:
        raise HTTPException(400, "La balanza no cuadra: corrige los libros antes de correr el modelo.")
    mapping = store.load_blob(ws_id, "mapping", [])
    pending = [m["code"] for m in mapping if m["needs_review"]]
    if pending:
        raise HTTPException(409, f"Faltan {len(pending)} cuentas por confirmar en el mapeo.")
    res = run_model(trial_balance_from_dict(tb_d), mapping)
    store.save_blob(ws_id, "model", res)
    return res


@app.post("/api/workspaces/{ws_id}/model")
def build_model(ws_id: str):
    ws = _ws(ws_id)
    _run(ws_id)
    ws["step"] = "plataforma" if ws.get("paid") else "adelanto"
    store.save_ws(ws)
    return preview(ws_id)


@app.get("/api/workspaces/{ws_id}/preview")
def preview(ws_id: str):
    """Lo que se ve antes de pagar: último mes con 3 cifras abiertas y el resto bloqueado."""
    ws = _ws(ws_id)
    res = store.load_blob(ws_id, "model")
    if not res:
        raise HTTPException(404, "El modelo no se ha generado.")
    last = res["months"][-1]
    s = res["summary"][last]
    k = res["kpis"][last]
    return {
        "month": last,
        "months": len(res["months"]),
        "open": {
            "Ingreso": s["Ingreso"],
            "Utilidad bruta": s["Utilidad bruta"],
            "Gross Margin": k["Gross Margin"],
        },
        "series": [{"month": m, "Ingreso": res["summary"][m]["Ingreso"]} for m in res["months"][-12:]],
        "locked": ["EBITDA", "Utilidad neta", "Balance general", "Flujo de efectivo", "Días clientes / proveedores",
                   "Deuda neta / EBITDA", "ROE / ROA", "Cash runway", "Input del modelo (Excel)"],
        "checks": res["checks"],
        "paid": ws.get("paid", False),
        "price_mxn": PRICE_MXN,
    }


@app.post("/api/workspaces/{ws_id}/checkout")
def checkout(ws_id: str):
    """Pago simulado. Aquí va Stripe Checkout / Mercado Pago."""
    ws = _ws(ws_id)
    ws["paid"] = True
    ws["paid_at"] = _now()
    if store.load_blob(ws_id, "model"):
        ws["step"] = "plataforma"
    store.save_ws(ws)
    return _public_ws(ws)


@app.get("/api/workspaces/{ws_id}/model")
def get_model(ws_id: str):
    ws = _ws(ws_id)
    if not ws.get("paid"):
        raise HTTPException(402, "El modelo completo se desbloquea con el pago.")
    res = store.load_blob(ws_id, "model")
    if not res:
        raise HTTPException(404, "El modelo no se ha generado.")
    return res


@app.get("/api/workspaces/{ws_id}/export/input.csv", response_class=PlainTextResponse)
def export_input(ws_id: str):
    ws = _ws(ws_id)
    if not ws.get("paid"):
        raise HTTPException(402, "Disponible después del pago.")
    tb_d = store.load_blob(ws_id, "balanza")
    res = store.load_blob(ws_id, "model")
    if not tb_d or not res:
        raise HTTPException(404, "El modelo no se ha generado.")
    csv_text = input_csv(trial_balance_from_dict(tb_d), store.load_blob(ws_id, "mapping", []), res["balance"])
    return PlainTextResponse(
        "﻿" + csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="input_{ws["company_slug"]}.csv"'},
    )


@app.get("/api/health")
def health():
    return {"ok": True}
