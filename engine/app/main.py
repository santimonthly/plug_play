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

from . import alta, lector, store
from .catalog import CATEGORY_TO_SECTION, CATEGORY_TO_SEGMENT, PL_CATEGORIES, catalog_dict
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
    """Lee los libros (cualquier formato que conozca el Lector), arma la balanza, valida y hace el alta:
    la IA propone las categorías de la empresa y el mapeo de cada cuenta. Nadie tiene que aprobarlo;
    lo dudoso queda en una categoría segura y marcado para auditoría."""
    ws = _ws(ws_id)
    if not any(f["kind"] == "mayor" for f in ws["files"]):
        raise HTTPException(400, "Sube al menos un archivo con tu contabilidad.")
    d = store.uploads_dir(ws_id)
    tb, notas, cuentas_ultimo, empresa_libros, movimientos = None, [], None, None, 0
    errores_lector = []
    if not any(f["kind"] == "saldos" for f in ws["files"]):
        try:
            tb, notas, extra = lector.leer_archivos([str(d / f["name"]) for f in ws["files"] if f["kind"] == "mayor"])
            cuentas_ultimo = extra["cuentas_ultimo_mes"]
        except lector.LectorError as e:
            errores_lector.append(str(e))
    if tb is None:
        # libro mayor de Odoo con saldos iniciales aparte: el lector original del motor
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
            raise HTTPException(422, " · ".join(errores_lector or errors))
        led = merge_ledgers(ledgers)
        tb = build_trial_balance(led, opening)
        empresa_libros = led.company
        movimientos = sum(a.n_movements for a in led.accounts.values())
    company = store.company(ws["company_slug"]) or {}
    mapping, info = alta.proponer_mapeo(tb, cuentas_ultimo, company, reglas_motor=lambda t: suggest_mapping(t, _library()))
    store.save_blob(ws_id, "balanza", tb.to_dict())
    store.save_blob(ws_id, "mapping", mapping)
    store.save_blob(ws_id, "alta", {**info, "lector": notas})
    ws["step"] = "validacion" if not tb.ok else "mapeo"
    ws["stats"] = {
        "empresa_en_libros": empresa_libros,
        "cuentas": len(tb.accounts),
        "movimientos": movimientos,
        "meses": tb.months,
        "formato": notas[0] if notas else "Libro mayor de Odoo",
        "metodo_mapeo": info["metodo"],
        "marcadas": sum(1 for m in mapping if m.get("flagged")),
        "a_revisar": 0,
        "mapeadas": len(mapping),
    }
    ws.pop("model_ready", None)
    store.save_ws(ws)
    return {"workspace": _public_ws(ws), "checks": [c.__dict__ for c in tb.checks], "ok": tb.ok, "notas": notas}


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


def _categorias(ws_id: str) -> list[dict]:
    info = store.load_blob(ws_id, "alta", {}) or {}
    return info.get("categorias") or [{"section": s, "category": c, "segment": seg}
                                      for s, cats in PL_CATEGORIES.items() for c, seg in cats]


@app.get("/api/workspaces/{ws_id}/catalog")
def get_ws_catalog(ws_id: str):
    """Las categorías de esta empresa (las que definió el alta) y las fijas del balance."""
    _ws(ws_id)
    pl: dict[str, list[dict]] = {s: [] for s in PL_CATEGORIES}
    for c in _categorias(ws_id):
        pl.setdefault(c["section"], []).append({"category": c["category"], "segment": c.get("segment", "")})
    return {"pl": pl, "bs": catalog_dict()["bs"], "review_threshold": REVIEW_THRESHOLD}


@app.get("/api/workspaces/{ws_id}/alta")
def get_alta(ws_id: str):
    """Qué hizo el alta: método (IA o reglas), notas de la IA, avisos de la validación y cuentas marcadas."""
    _ws(ws_id)
    info = store.load_blob(ws_id, "alta", {}) or {}
    mapping = store.load_blob(ws_id, "mapping", [])
    return {**{k: info.get(k) for k in ("metodo", "notas", "avisos", "lector", "modelo")},
            "marcadas": [m for m in mapping if m.get("flagged")]}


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
        propias = {c["category"]: c for c in _categorias(ws_id)}
        if e.category in propias:
            sec, seg = propias[e.category]["section"], propias[e.category].get("segment", "")
        elif e.category in CATEGORY_TO_SECTION and CATEGORY_TO_SECTION[e.category] not in PL_CATEGORIES:
            sec, seg = CATEGORY_TO_SECTION[e.category], ""
        else:
            raise HTTPException(400, f"Categoría desconocida: {e.category}")
        m.update(
            category=e.category,
            section=sec,
            segment=seg,
            flagged=False,
            flag_reason="",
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
    # el mapeo no espera aprobación: lo marcado ya está en una categoría segura y se revisa después
    res = run_model(trial_balance_from_dict(tb_d), mapping, _categorias(ws_id))
    res["marcadas"] = sum(1 for m in mapping if m.get("flagged"))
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
        "metodo_mapeo": (ws.get("stats") or {}).get("metodo_mapeo"),
        "marcadas": res.get("marcadas", 0),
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
    """ia: si el motor encontró la llave para el alta con IA. Si es false, el mapeo se hace con reglas."""
    return {"ok": True, "ia": alta.ia_disponible(), "proveedor": os.getenv("PROVEEDOR") or "anthropic"}


@app.on_event("startup")
def _aviso_ia():
    if alta.ia_disponible():
        print(f"Alta de cliente: con IA ({os.getenv('PROVEEDOR') or 'anthropic'}, {os.getenv('MODELO_MAPA') or 'claude-sonnet-5-5'})", flush=True)
    else:
        print("OJO Alta de cliente: SIN IA. No encontré ANTHROPIC_API_KEY (ni PROVEEDOR=vertex con GCP_PROYECTO) en "
              "engine/.env ni en la terminal. El mapeo se hará con reglas.", flush=True)
