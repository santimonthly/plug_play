"""Mapeo de cuentas contables al Input del modelo.

Orden de decisión para cada cuenta:
  1. Memoria: mapeos que ya hicieron los financieros (librería) por código y nombre.
  2. Reglas por código agrupador SAT (los catálogos de Odoo México lo siguen).
  3. Parecido de nombre contra la memoria.
  4. Agente externo (opcional, MONTHLY_AGENT_URL) para lo que siga con baja confianza.

Cada sugerencia trae confianza y candidatos. Por debajo de REVIEW_THRESHOLD la
cuenta va a la cola de confirmación del cliente.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

from .catalog import CATEGORY_TO_SECTION, CATEGORY_TO_SEGMENT
from .trial_balance import TrialBalance

REVIEW_THRESHOLD = 0.8
LIB_PATH = Path(__file__).resolve().parent.parent / "seed" / "mapping_library.json"

STOP = {"de", "del", "la", "el", "los", "las", "y", "a", "en", "por", "para", "con", "nacional", "nacionales", "gcv"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s)


def tokens(s: str) -> set[str]:
    return {t for t in norm(s).split() if len(t) > 2 and t not in STOP}


def sim(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def load_library() -> dict:
    if LIB_PATH.exists():
        return json.loads(LIB_PATH.read_text(encoding="utf-8"))
    return {"accounts": [], "groups": []}


# ---------------------------------------------------------------- reglas SAT
BS_PREFIX_RULES: list[tuple[str, str, float]] = [
    ("101", "Caja Chica", 0.95), ("102", "Bancos", 0.95), ("103", "Inversiones Temporales", 0.9),
    ("104", "Inversiones Temporales", 0.75), ("105", "Clientes", 0.95), ("106", "Cuentas por Cobrar", 0.8),
    ("107", "Cuentas por Cobrar", 0.9), ("108", "Clientes", 0.85), ("109", "Pagos Anticipados", 0.9),
    ("110", "Impuestos por Cobrar", 0.8), ("111", "Impuestos por Cobrar", 0.8), ("112", "Impuestos por Cobrar", 0.8),
    ("113", "Impuestos por Cobrar", 0.9), ("114", "Impuestos por Cobrar", 0.7), ("115", "Inventario", 0.95),
    ("116", "Inventario", 0.8), ("117", "Cuentas por Cobrar", 0.6), ("118", "Impuestos por Cobrar", 0.9),
    ("119", "Impuestos por Cobrar", 0.9), ("120", "Pagos Anticipados", 0.9), ("121", "Cuentas por Cobrar", 0.6),
    ("171", "Depreciación Acumulada", 0.95), ("172", "Depreciación Acumulada", 0.8),
    ("173", "Otros Activos LP", 0.8), ("174", "Activo Intangible", 0.7), ("175", "Activo Intangible", 0.7),
    ("176", "Activo Intangible", 0.7), ("177", "Activo Intangible", 0.7), ("178", "Activo Intangible", 0.7),
    ("179", "Activo Intangible", 0.7), ("180", "Activo Intangible", 0.7), ("181", "Otros Activos LP", 0.6),
    ("182", "Otros Activos LP", 0.6), ("183", "Amortización Acumulada", 0.95), ("184", "Otros Activos LP", 0.9),
    ("185", "Otros Activos LP", 0.6), ("186", "Otros Activos LP", 0.6), ("187", "Otros Activos LP", 0.6),
    ("188", "Otros Activos LP", 0.6), ("189", "Otros Activos LP", 0.6), ("190", "Otros Activos LP", 0.6),
    ("191", "Otros Activos LP", 0.6),
    ("201", "Proveedores", 0.95), ("202", "Deuda Corto Plazo", 0.6), ("203", "Cobros Anticipados", 0.7),
    ("204", "Deuda Corto Plazo", 0.75), ("205", "Cuentas por Pagar", 0.85), ("206", "Cobros Anticipados", 0.85),
    ("207", "Cuentas por Pagar", 0.6), ("208", "Impuestos por Pagar", 0.9), ("209", "Impuestos por Pagar", 0.9),
    ("210", "Cuentas por Pagar", 0.85), ("211", "Cuentas por Pagar", 0.85), ("212", "Cuentas por Pagar", 0.7),
    ("213", "Impuestos por Pagar", 0.9), ("214", "Impuestos por Pagar", 0.7), ("215", "Impuestos por Pagar", 0.7),
    ("216", "Impuestos por Pagar", 0.9), ("217", "Cuentas por Pagar", 0.8), ("218", "Cuentas por Pagar", 0.6),
    ("251", "Deuda Largo Plazo", 0.75), ("252", "Deuda Largo Plazo", 0.9), ("253", "Otros Pasivos LP", 0.8),
    ("254", "Otros Pasivos LP", 0.6), ("255", "Otros Pasivos LP", 0.6), ("256", "Otros Pasivos LP", 0.6),
    ("257", "Otros Pasivos LP", 0.6), ("258", "Otros Pasivos LP", 0.6), ("259", "Otros Pasivos LP", 0.6),
    ("260", "Otros Pasivos LP", 0.6),
    ("301", "Capital de Accionistas", 0.9), ("302", "Capital de Accionistas", 0.85), ("303", "Capital de Accionistas", 0.8),
    ("304", "Utilidades Retenidas", 0.9), ("305", "Utilidades Retenidas", 0.85), ("306", "Utilidades Retenidas", 0.7),
]

KEYWORD_RULES: list[tuple[str, str, float]] = [
    (r"publicidad|marketing|promoc|degustac|promotor|patrocin|expo|campan", "Ventas, marketing y logística", 0.85),
    (r"flete|acarreo|logistic|envio|paqueter", "Ventas, marketing y logística", 0.8),
    (r"comision.*venta|comision.*tarjeta|portal", "Ventas, marketing y logística", 0.8),
    (r"viatic|viaje|combustible|gasolina", "Ventas, marketing y logística", 0.8),
    (r"honorario|asesor|consultor", "Servicios, instalaciones y honorarios", 0.85),
    (r"arrendamiento|renta", "Servicios, instalaciones y honorarios", 0.85),
    (r"telefon|internet|energia|electric|agua|limpieza|vigilancia|mantenimiento|papeler|seguro|suscrip|software", "Servicios, instalaciones y honorarios", 0.8),
    (r"imss|infonavit|\bsar\b|impuesto estatal|nomina", "Cargas sociales e impuestos", 0.85),
    (r"recargo|actualizacion|multa|impuestos y derechos", "Cargas sociales e impuestos", 0.75),
    (r"sueldo|salario|aguinaldo|vacacion|prima |gratificac|prestacion|fondo de ahorro|bono|tiempo extra|capacitac|reclutamiento|uniforme", "Nómina y prestaciones", 0.85),
    (r"no deducible|overhead|donativ", "Otros gastos", 0.8),
]


def _opex_by_subaccount(code: str, name: str) -> tuple[str, float, str]:
    n = norm(name)
    for pat, cat, conf in KEYWORD_RULES:
        if re.search(pat, n):
            return cat, conf, f"nombre contiene «{re.search(pat, n).group(0)}»"
    parts = code.split(".")
    try:
        sub = int(parts[1])
    except (IndexError, ValueError):
        return "Otros gastos", 0.5, "subcuenta SAT no reconocida"
    if sub <= 25 or sub in (30, 62, 77):
        return "Nómina y prestaciones", 0.8, f"subcuenta SAT {sub:02d} (personal)"
    if 26 <= sub <= 29 or sub in (58, 59):
        return "Cargas sociales e impuestos", 0.8, f"subcuenta SAT {sub:02d} (cargas/impuestos)"
    if 34 <= sub <= 47 or 50 <= sub <= 57 or sub in (60, 63, 64):
        return "Servicios, instalaciones y honorarios", 0.75, f"subcuenta SAT {sub:02d} (servicios)"
    if sub in (48, 49, 61, 72, 74, 75):
        return "Ventas, marketing y logística", 0.75, f"subcuenta SAT {sub:02d} (ventas/logística)"
    if sub in (83, 84):
        return "Otros gastos", 0.75, f"subcuenta SAT {sub:02d} (otros)"
    return "Otros gastos", 0.5, f"subcuenta SAT {sub:02d}"


def rule_for(code: str, name: str) -> tuple[str, float, str]:
    c = code.strip()
    n = norm(name)
    p3 = c[:3]
    if c.startswith(("1", "2", "3")):
        if p3.isdigit() and 151 <= int(p3) <= 170:
            return "Activo Fijo", 0.9, f"grupo SAT {p3} (activo fijo)"
        for pre, cat, conf in BS_PREFIX_RULES:
            if c.startswith(pre):
                return cat, conf, f"grupo SAT {pre}"
        return ("Cuentas por Cobrar" if c.startswith("1") else "Cuentas por Pagar" if c.startswith("2") else "Utilidades Retenidas"), 0.4, "grupo SAT no reconocido"
    if c.startswith("8"):
        return "Utilidades Retenidas", 0.5, "cuenta de orden: los financieros la mandan a utilidades retenidas; confirmar"
    if c.startswith("401"):
        return "Ingreso neto", 0.95, "grupo SAT 401 (ventas)"
    if c.startswith("402"):
        return "Devoluciones y descuentos", 0.85, "grupo SAT 402 (descuentos y devoluciones)"
    if c.startswith("403"):
        return "Ingreso neto", 0.8, "grupo SAT 403 (otros ingresos)"
    if c.startswith("5"):
        if re.search(r"envio.*cliente|flete.*cliente|entrega", n):
            return "Logística a cliente", 0.85, "costo de envío a cliente"
        if c.startswith("501.06") or re.search(r"sueldo|salario|mano de obra", n):
            return "Mano de Obra directa", 0.9, "grupo SAT 501.06 (mano de obra)"
        if re.search(r"descuento|devoluc", n):
            return "Devoluciones y descuentos", 0.75, "nombre indica descuento/devolución"
        return "Materias primas y producción", 0.75 if c.startswith("501") else 0.6, f"grupo SAT {p3} (costo)"
    if c.startswith(("613", "614")) or re.search(r"depreciac|amortizac", n):
        return "Depreciación y amortización", 0.95, "depreciación/amortización"
    if c.startswith("611") or re.search(r"\bisr\b|\bptu\b|impuesto.*utilidad", n):
        return "Impuestos", 0.8, "impuestos a la utilidad"
    if c.startswith(("6",)):
        return _opex_by_subaccount(c, name)
    if c.startswith("701.01") or c.startswith("702.01") or "cambiar" in n:
        return "Fluctuación Cambiaria", 0.9, "fluctuación cambiaria"
    if c.startswith(("701", "702")):
        return "Gasto financiero", 0.8, "grupo SAT 701/702 (financieros)"
    if c.startswith(("703", "704")):
        return "Otros Ingresos/Gastos", 0.85, "grupo SAT 703/704 (otros)"
    return "Otros Ingresos/Gastos", 0.4, "código no reconocido"


def clean_concept(name: str) -> str:
    s = re.sub(r"\s+", " ", name).strip()
    s = re.sub(r"\b(GCV|S\.?A\.? de C\.?V\.?)\b", "", s).strip(" -")
    return s[:1].upper() + s[1:] if s else s


def suggest_mapping(tb: TrialBalance, library: dict | None = None) -> list[dict]:
    lib = library or load_library()
    by_code = {a["code"]: a for a in lib.get("accounts", [])}
    groups = {g["prefix"]: g for g in lib.get("groups", [])}
    pl_lib = [a for a in lib.get("accounts", []) if CATEGORY_TO_SECTION.get(a["category"]) in ("Ingreso", "Costo", "Gasto", "Otras")]
    out = []
    for a in tb.accounts:
        active = abs(a.opening) > 0.005 or any(abs(v) > 0.005 for v in a.net.values())
        if not active:
            continue
        cands: dict[str, tuple[float, str]] = {}

        def add(cat: str, conf: float, why: str):
            if cat not in cands or cands[cat][0] < conf:
                cands[cat] = (conf, why)

        concept = None
        rcat, rconf, rwhy = rule_for(a.code, a.name)
        add(rcat, rconf, rwhy)

        m = by_code.get(a.code)
        if m:
            s = sim(m["name"], a.name)
            if s >= 0.5 or norm(m["name"]) == norm(a.name):
                add(m["category"], 0.97, "igual a un modelo anterior (código y nombre)")
                concept = m.get("concept") or None
            else:
                add(m["category"], 0.7, f"mismo código que un modelo anterior pero otro nombre («{m['name']}»)")
        elif a.code[:3] in groups and a.kind in ("activo", "pasivo", "capital"):
            g = groups[a.code[:3]]
            add(g["category"], 0.9, f"grupo {a.code[:3]} ({g['name']}) en un modelo anterior")

        if a.kind == "resultados" and not m:
            best = max(pl_lib, key=lambda x: sim(x["name"], a.name), default=None)
            if best:
                s = sim(best["name"], a.name)
                if s >= 0.5:
                    conf = 0.6 + 0.3 * s
                    if best["category"] == rcat:
                        conf = min(0.95, conf + 0.1)
                    add(best["category"], conf, f"se parece a «{best['name']}» de un modelo anterior")
                    if s >= 0.75:
                        concept = best.get("concept")

        ranked = sorted(cands.items(), key=lambda kv: -kv[1][0])
        cat, (conf, why) = ranked[0]
        # Si hay dos candidatos cercanos, que lo revise una persona
        close = len(ranked) > 1 and ranked[1][1][0] >= conf - 0.1 and ranked[1][0] != cat
        section = CATEGORY_TO_SECTION.get(cat)
        is_pl = section in ("Ingreso", "Costo", "Gasto", "Otras")
        needs = conf < REVIEW_THRESHOLD or close or a.kind == "orden"
        out.append(
            {
                "code": a.code,
                "name": a.name,
                "kind": a.kind,
                "section": section,
                "category": cat,
                "segment": CATEGORY_TO_SEGMENT.get(cat, ""),
                "concept": (concept or clean_concept(a.name)) if is_pl else "",
                "confidence": round(conf, 2),
                "reason": why,
                "source": "memoria" if "modelo anterior" in why else "reglas",
                "needs_review": needs,
                "confirmed": False,
                "candidates": [{"category": c, "confidence": round(v[0], 2), "reason": v[1]} for c, v in ranked[:3]],
                "total": round(sum(a.net.values()), 2),
            }
        )
    return apply_agent(tb, out)


def apply_agent(tb: TrialBalance, mapping: list[dict]) -> list[dict]:
    """Manda a los agentes de Monthly las cuentas dudosas (si MONTHLY_AGENT_URL está configurado).

    Contrato en docs/contrato-agente.md. Si el agente no responde, nos quedamos con las reglas.
    """
    url = os.environ.get("MONTHLY_AGENT_URL")
    pending = [m for m in mapping if m["needs_review"]]
    if not url or not pending:
        return mapping
    try:
        import httpx

        payload = {
            "accounts": [{k: m[k] for k in ("code", "name", "kind", "total", "category", "confidence")} for m in pending],
            "categories": sorted(CATEGORY_TO_SECTION),
        }
        r = httpx.post(url.rstrip("/") + "/map-accounts", json=payload, timeout=60)
        r.raise_for_status()
        by_code = {s["code"]: s for s in r.json().get("suggestions", [])}
    except Exception as e:  # el MVP nunca se cae por el agente
        for m in pending:
            m["agent_error"] = str(e)[:200]
        return mapping
    for m in mapping:
        s = by_code.get(m["code"])
        if not s or s.get("category") not in CATEGORY_TO_SECTION:
            continue
        if s.get("confidence", 0) > m["confidence"]:
            m.update(
                category=s["category"],
                section=CATEGORY_TO_SECTION[s["category"]],
                segment=CATEGORY_TO_SEGMENT.get(s["category"], ""),
                confidence=round(s["confidence"], 2),
                reason=s.get("reason", "agente"),
                source="agente",
                concept=s.get("concept") or m["concept"],
            )
            m["needs_review"] = m["confidence"] < REVIEW_THRESHOLD or m["kind"] == "orden"
    return mapping
