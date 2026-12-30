"""Modelo financiero Monthly (réplica determinista de la hoja de Cálculos).

Entradas: balanza mensual + mapeo confirmado.
Salidas por mes: estado de resultados (sección → categoría → concepto), balance
por categoría, flujo de efectivo indirecto y KPIs.

Convenciones (las mismas del Input):
  * Estado de resultados: ingresos positivos, costos y gastos negativos.
  * Balance: activos, pasivos y capital en positivo de su naturaleza.
Sin IA: mismos datos → mismos números.
"""
from __future__ import annotations

import calendar
from collections import defaultdict

from .catalog import BS_CATEGORIES, PL_CATEGORIES
from .trial_balance import TrialBalance

TAX_RATE = 0.30  # tasa para NOPAT (igual que el modelo en Excel)


def _days(month: str) -> int:
    y, m = map(int, month.split("-"))
    return calendar.monthrange(y, m)[1]


def _div(a: float, b: float) -> float | None:
    return None if not b else a / b


def pl_catalog(mapping: list[dict], categories: list[dict] | None = None) -> dict[str, list[tuple[str, str]]]:
    """Categorías del estado de resultados de esta empresa, en orden: las que definió el alta (o las fijas del
    catálogo) más cualquier otra que traiga el mapeo."""
    base: dict[str, list[tuple[str, str]]] = {s: [] for s in PL_CATEGORIES}
    fuente = categories or [{"section": s, "category": c, "segment": seg} for s, cats in PL_CATEGORIES.items() for c, seg in cats]
    for c in fuente:
        if c["section"] in base and c["category"] not in [x for x, _ in base[c["section"]]]:
            base[c["section"]].append((c["category"], c.get("segment", "")))
    for m in mapping:
        sec = m.get("section")
        if sec in base and m["category"] not in [x for x, _ in base[sec]]:
            base[sec].append((m["category"], m.get("segment", "")))
    return base


def run_model(tb: TrialBalance, mapping: list[dict], categories: list[dict] | None = None) -> dict:
    months = tb.months
    mp = {m["code"]: m for m in mapping}
    pl_catalog_ = pl_catalog(mapping, categories)
    pl_cats = {c for cats in pl_catalog_.values() for c, _ in cats}
    asset_cats = BS_CATEGORIES["Activo circulante"] + BS_CATEGORIES["Activo no circulante"]

    # ------------------------------------------------------ estado de resultados
    # lines[(section, category, concept)][month]
    lines: dict[tuple[str, str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    cum_pl = {m: 0.0 for m in months}  # utilidad acumulada (incluye saldos iniciales de resultados)
    cum_pl_open = 0.0
    bs_cat: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    bs_open: dict[str, float] = defaultdict(float)
    unmapped = []
    for a in tb.accounts:
        m = mp.get(a.code)
        if not m:
            if abs(a.opening) > 0.005 or any(abs(v) > 0.005 for v in a.net.values()):
                unmapped.append(a.code)
            continue
        cat = m["category"]
        if m.get("section") in PL_CATEGORIES and cat in pl_cats:
            key = (m["section"], cat, m.get("concept") or a.name)
            for mo in months:
                lines[key][mo] += -a.net[mo]
                cum_pl[mo] += -a.closing[mo]
            cum_pl_open += -a.opening
        else:
            sign = 1 if cat in asset_cats else -1
            for mo in months:
                bs_cat[cat][mo] += sign * a.closing[mo]
            bs_open[cat] += sign * a.opening
    for mo in months:
        bs_cat["Utilidades Retenidas"][mo] += cum_pl[mo]
    bs_open["Utilidades Retenidas"] += cum_pl_open

    def sec_total(sec: str) -> dict[str, float]:
        return {mo: sum(v[mo] for (s, _, _), v in lines.items() if s == sec) for mo in months}

    def cat_total(cat: str) -> dict[str, float]:
        return {mo: sum(v[mo] for (_, c, _), v in lines.items() if c == cat) for mo in months}

    ing, cos, gas, otr = (sec_total(s) for s in ("Ingreso", "Costo", "Gasto", "Otras"))
    ub = {mo: ing[mo] + cos[mo] for mo in months}
    ebitda = {mo: ub[mo] + gas[mo] for mo in months}
    un = {mo: ebitda[mo] + otr[mo] for mo in months}
    dya = cat_total("Depreciación y amortización")
    finx = cat_total("Gasto financiero")

    pl_struct = []
    for sec, cats in pl_catalog_.items():
        sec_lines = []
        for cat, seg in cats:
            concepts = sorted({k[2] for k in lines if k[1] == cat})
            if not concepts:
                continue
            sec_lines.append(
                {
                    "category": cat,
                    "segment": seg,
                    "values": {mo: round(sum(lines[(sec, cat, c)][mo] for c in concepts), 2) for mo in months},
                    "concepts": [
                        {"concept": c, "values": {mo: round(lines[(sec, cat, c)][mo], 2) for mo in months}}
                        for c in concepts
                    ],
                }
            )
        pl_struct.append({"section": sec, "categories": sec_lines})

    # ---------------------------------------------------------------- balance
    def g(cat: str, mo: str | None) -> float:
        return bs_open[cat] if mo is None else bs_cat[cat][mo]

    def bs_at(mo: str | None) -> dict[str, float]:
        d = {c: g(c, mo) for grp in BS_CATEGORIES.values() for c in grp}
        d["Activo circulante"] = sum(d[c] for c in BS_CATEGORIES["Activo circulante"])
        d["Activo no circulante"] = sum(d[c] for c in BS_CATEGORIES["Activo no circulante"])
        d["Total activo"] = d["Activo circulante"] + d["Activo no circulante"]
        d["Pasivo circulante"] = sum(d[c] for c in BS_CATEGORIES["Pasivo circulante"])
        d["Pasivo no circulante"] = sum(d[c] for c in BS_CATEGORIES["Pasivo no circulante"])
        d["Total pasivo"] = d["Pasivo circulante"] + d["Pasivo no circulante"]
        d["Total capital"] = d["Capital de Accionistas"] + d["Utilidades Retenidas"]
        d["Pasivo y capital"] = d["Total pasivo"] + d["Total capital"]
        d["Check"] = d["Total activo"] - d["Pasivo y capital"]
        return d

    bs = {mo: bs_at(mo) for mo in months}
    prev = {mo: (bs_at(None) if i == 0 else bs[months[i - 1]]) for i, mo in enumerate(months)}

    # ------------------------------------------------------- flujo de efectivo
    cf = {}
    for mo in months:
        b, p = bs[mo], prev[mo]
        d = lambda *cats: sum(b[c] - p[c] for c in cats)  # noqa: E731
        row = {
            "Utilidad neta": un[mo],
            "(+) Depreciación": -d("Depreciación Acumulada", "Amortización Acumulada"),
            "(+/-) Clientes": -d("Clientes"),
            "(+/-) Por cobrar": -d("Impuestos por Cobrar", "Cuentas por Cobrar", "Pagos Anticipados"),
            "(+/-) Inventario": -d("Inventario"),
            "(+/-) Proveedores": d("Proveedores"),
            "(+/-) Por pagar": d("Impuestos por Pagar", "Cuentas por Pagar", "Cobros Anticipados"),
            "(+/-) Deuda corto plazo": d("Deuda Corto Plazo"),
        }
        row["Flujo de operación"] = sum(row.values())
        capex = d("Activo Fijo", "Activo Intangible", "Otros Activos LP")
        row["(+/-) Activo fijo"] = -capex
        row["(+/-) Inversiones temporales"] = -d("Inversiones Temporales")
        row["Flujo de inversión"] = row["(+/-) Activo fijo"] + row["(+/-) Inversiones temporales"]
        row["(+/-) Deuda largo plazo"] = d("Deuda Largo Plazo")
        row["(+/-) Otros pasivos LP"] = d("Otros Pasivos LP")
        row["(+/-) Capital"] = d("Total capital") - un[mo]
        row["Flujo de financiamiento"] = row["(+/-) Deuda largo plazo"] + row["(+/-) Otros pasivos LP"] + row["(+/-) Capital"]
        row["Flujo de efectivo"] = row["Flujo de operación"] + row["Flujo de inversión"] + row["Flujo de financiamiento"]
        row["Flujo libre de efectivo"] = row["Flujo de operación"] - capex
        row["Check"] = d("Bancos", "Caja Chica") - row["Flujo de efectivo"]
        cf[mo] = row

    # ------------------------------------------------------------------ KPIs
    def window(series: dict[str, float], i: int, n: int) -> tuple[float, int]:
        lo = max(0, i - n + 1)
        return sum(series[months[j]] for j in range(lo, i + 1)), i - lo + 1

    kpis = {}
    for i, mo in enumerate(months):
        b = bs[mo]
        days = _days(mo)
        ing12, n12 = window(ing, i, 12)
        cos12, _ = window(cos, i, 12)
        gas12, _ = window(gas, i, 12)
        ebitda12, _ = window(ebitda, i, 12)
        un12, _ = window(un, i, 12)
        dya12, _ = window(dya, i, 12)
        fin12, _ = window(finx, i, 12)
        ing3, n3 = window(ing, i, 3)
        cos3, _ = window(cos, i, 3)
        ocf12 = sum(cf[months[j]]["Flujo de operación"] for j in range(max(0, i - 11), i + 1))
        fcf12 = sum(cf[months[j]]["Flujo libre de efectivo"] for j in range(max(0, i - 11), i + 1))
        ebit, ebit12 = ebitda[mo] + dya[mo], ebitda12 + dya12
        avg_ing12, avg_cos12 = ing12 / n12, -cos12 / n12
        avg_ing3, avg_cos3 = ing3 / n3, -cos3 / n3
        efectivo = b["Bancos"] + b["Caja Chica"] + b["Inversiones Temporales"]
        por_cobrar = b["Clientes"] + b["Impuestos por Cobrar"] + b["Cuentas por Cobrar"] + b["Pagos Anticipados"]
        deuda = b["Deuda Corto Plazo"] + b["Deuda Largo Plazo"]
        deuda_neta = deuda - b["Bancos"]
        dso12 = _div(b["Clientes"], avg_ing12)
        dio12 = _div(b["Inventario"], avg_ing12)
        dpo12 = _div(b["Proveedores"], avg_cos12)
        dso3 = _div(b["Clientes"], avg_ing3)
        dio3 = _div(b["Inventario"], avg_ing3)
        dpo3 = _div(b["Proveedores"], avg_cos3)
        dd = lambda x: None if x is None else x * days  # noqa: E731
        k = {
            "meses_ltm": n12,
            "Ingreso LTM": ing12,
            "EBITDA LTM": ebitda12,
            "Utilidad neta LTM": un12,
            "Gross Margin": _div(ub[mo], ing[mo]),
            "EBITDA Margin": _div(ebitda[mo], ing[mo]),
            "Net Margin": _div(un[mo], ing[mo]),
            "Operating Margin": _div(ebit, ing[mo]),
            "NOPAT Margin": _div(ebit * (1 - TAX_RATE), ing[mo]),
            "Gross Margin LTM": _div(ing12 + cos12, ing12),
            "EBITDA Margin LTM": _div(ebitda12, ing12),
            "Net Margin LTM": _div(un12, ing12),
            "Operating Margin LTM": _div(ebit12, ing12),
            "NOPAT LTM": ebit12 * (1 - TAX_RATE),
            "OCF LTM": ocf12,
            "OCF Margin LTM": _div(ocf12, ing12),
            "FCF LTM": fcf12,
            "FCF Margin LTM": _div(fcf12, ing12),
            "Días clientes 12m": dd(dso12),
            "Días inventario 12m": dd(dio12),
            "Días proveedores 12m": dd(dpo12),
            "Ciclo de conversión 12m": None if None in (dso12, dio12, dpo12) else dd(dso12 + dio12 - dpo12),
            "Días clientes 3m": dd(dso3),
            "Días inventario 3m": dd(dio3),
            "Días proveedores 3m": dd(dpo3),
            "Ciclo de conversión 3m": None if None in (dso3, dio3, dpo3) else dd(dso3 + dio3 - dpo3),
            "Current Ratio": _div(b["Activo circulante"], b["Pasivo circulante"]),
            "Quick Ratio": _div(b["Activo circulante"] - b["Inventario"], b["Pasivo circulante"]),
            "Cash Ratio": _div(b["Bancos"], b["Pasivo circulante"]),
            "Capital de trabajo": por_cobrar + b["Inventario"] - b["Pasivo circulante"],
            "Efectivo": efectivo,
            "Cash Runway (meses)": _div(efectivo, -gas12 / n12) if gas12 else None,
            "Deuda total": deuda,
            "Deuda neta": deuda_neta,
            "Deuda total / EBITDA": _div(deuda, ebitda12),
            "Deuda neta / EBITDA": _div(deuda_neta, ebitda12),
            "Cobertura de intereses": _div(ebitda12, -fin12),
            "ROE": _div(un12, b["Total capital"]),
            "ROA": _div(un12, b["Total activo"]),
            "Liability Ratio": _div(b["Total pasivo"], b["Total activo"]),
            "Equity Multiplier": _div(b["Total activo"], b["Total capital"]),
        }
        kpis[mo] = k

    r2 = lambda d: {k: (None if v is None else round(v, 4)) for k, v in d.items()}  # noqa: E731
    summary = {
        mo: r2(
            {
                "Ingreso": ing[mo], "Costo": cos[mo], "Utilidad bruta": ub[mo], "Gasto": gas[mo],
                "EBITDA": ebitda[mo], "Otras cuentas": otr[mo], "Utilidad neta": un[mo],
            }
        )
        for mo in months
    }
    return {
        "months": months,
        "summary": summary,
        "pl": pl_struct,
        "balance": {mo: r2(v) for mo, v in bs.items()},
        "cashflow": {mo: r2(v) for mo, v in cf.items()},
        "kpis": {mo: r2(v) for mo, v in kpis.items()},
        "unmapped": unmapped,
        "checks": {
            "balance_cuadra": all(abs(bs[mo]["Check"]) < 1 for mo in months),
            "flujo_cuadra": all(abs(cf[mo]["Check"]) < 1 for mo in months),
        },
    }
