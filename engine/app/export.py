"""Exporta el Input en el mismo formato que usan los financieros en Excel."""
from __future__ import annotations

import csv
import io

from .catalog import BS_CATEGORIES
from .trial_balance import TrialBalance


def _mlabel(m: str) -> str:
    y, mo = m.split("-")
    return ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][int(mo)] + "-" + y[2:]


def input_csv(tb: TrialBalance, mapping: list[dict], balance: dict) -> str:
    mp = {m["code"]: m for m in mapping}
    months = tb.months
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["FINANCIAL INPUT"])
    w.writerow(["Sección", "Nombre identificable", "Código contable", "Categoría", "# Segmento", "ConcePresupuesto"] + [_mlabel(m) for m in months])
    for sec in ("Ingreso", "Costo", "Gasto", "Otras"):
        w.writerow([])
        w.writerow([sec])
        for a in tb.accounts:
            m = mp.get(a.code)
            if not m or m["section"] != sec:
                continue
            w.writerow([sec, a.name, a.code, m["category"], m.get("segment", ""), m.get("concept", "")]
                       + [round(-a.net[mo], 2) + 0.0 for mo in months])
    w.writerow([])
    w.writerow(["Balance general (saldos al cierre)"])
    for grp, cats in BS_CATEGORIES.items():
        for c in cats:
            w.writerow([grp, c, "", c, "", ""] + [round(balance[mo][c], 2) + 0.0 for mo in months])
    return buf.getvalue()
