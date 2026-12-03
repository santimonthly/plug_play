"""Balanza de comprobación mensual + validaciones de cuadre.

Convención interna: saldo deudor positivo (debe - haber).
Todo es aritmética: si un número no cuadra aquí, no se corre el modelo.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .ledger import Ledger

TOL = 1.0  # tolerancia de cuadre en pesos


def account_kind(code: str) -> str:
    """Naturaleza por el primer dígito del código agrupador SAT."""
    c = code.strip()
    if c.startswith("1"):
        return "activo"
    if c.startswith("2"):
        return "pasivo"
    if c.startswith("3"):
        return "capital"
    if c.startswith("8"):
        return "orden"
    return "resultados"  # 4xx-7xx y códigos raros (p. ej. 999000002 de Odoo)


@dataclass
class TBAccount:
    code: str
    name: str
    kind: str
    opening: float
    net: dict[str, float]
    closing: dict[str, float]
    debe: float
    haber: float


@dataclass
class Check:
    id: str
    label: str
    status: str  # ok | warn | error
    detail: str = ""


@dataclass
class TrialBalance:
    months: list[str]
    accounts: list[TBAccount]
    checks: list[Check] = field(default_factory=list)
    has_opening: bool = False

    @property
    def ok(self) -> bool:
        return all(c.status != "error" for c in self.checks)

    def to_dict(self) -> dict:
        return {
            "months": self.months,
            "has_opening": self.has_opening,
            "ok": self.ok,
            "checks": [c.__dict__ for c in self.checks],
            "accounts": [
                {
                    "code": a.code,
                    "name": a.name,
                    "kind": a.kind,
                    "opening": round(a.opening, 2),
                    "debe": round(a.debe, 2),
                    "haber": round(a.haber, 2),
                    "net": {m: round(v, 2) for m, v in a.net.items()},
                    "closing": {m: round(v, 2) for m, v in a.closing.items()},
                }
                for a in self.accounts
            ],
        }


def _month_range(first: str, last: str) -> list[str]:
    y, m = map(int, first.split("-"))
    ly, lm = map(int, last.split("-"))
    out = []
    while (y, m) <= (ly, lm):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def _fmt(v: float) -> str:
    return f"-${abs(v):,.2f}" if v < -0.005 else f"${abs(v):,.2f}"


def build_trial_balance(ledger: Ledger, opening: dict[str, tuple[str, float]] | None = None) -> TrialBalance:
    opening = opening or {}
    all_months = sorted({m for a in ledger.accounts.values() for m in a.movements})
    if not all_months:
        tb = TrialBalance(months=[], accounts=[])
        tb.checks.append(Check("datos", "Hay movimientos en los libros", "error", "No encontré movimientos con fecha."))
        return tb
    months = _month_range(all_months[0], all_months[-1])
    codes = sorted(set(ledger.accounts) | set(opening))
    accounts: list[TBAccount] = []
    for code in codes:
        a = ledger.accounts.get(code)
        name = a.name if a else opening[code][0]
        op = opening.get(code, ("", 0.0))[1]
        net, closing, run = {}, {}, op
        d_tot = h_tot = 0.0
        for m in months:
            d, h = (a.movements.get(m, [0.0, 0.0]) if a else [0.0, 0.0])
            d_tot += d
            h_tot += h
            net[m] = d - h
            run += d - h
            closing[m] = run
        accounts.append(TBAccount(code, name, account_kind(code), op, net, closing, d_tot, h_tot))

    tb = TrialBalance(months=months, accounts=accounts, has_opening=bool(opening))
    checks = tb.checks

    # 1. Cargos = abonos en todo el periodo
    D = sum(a.debe for a in accounts)
    H = sum(a.haber for a in accounts)
    checks.append(
        Check(
            "cargos_abonos",
            "Cargos = abonos en todo el periodo",
            "ok" if abs(D - H) <= TOL else "error",
            f"Debe {_fmt(D)} · Haber {_fmt(H)} · diferencia {_fmt(D - H)}",
        )
    )

    # 2. Cargos = abonos mes por mes
    bad = []
    for m in months:
        s = sum(a.net[m] for a in accounts)
        if abs(s) > TOL:
            bad.append(f"{m}: {_fmt(s)}")
    checks.append(
        Check(
            "cuadre_mensual",
            "Cada mes cuadra (pólizas completas)",
            "ok" if not bad else "error",
            "Todos los meses cuadran." if not bad else "Meses descuadrados: " + "; ".join(bad[:6]),
        )
    )

    # 3. Totales del encabezado de cada cuenta vs. suma de sus movimientos
    mism = []
    for code, a in ledger.accounts.items():
        if a.header_debe is None:
            continue
        sd = sum(v[0] for v in a.movements.values())
        sh = sum(v[1] for v in a.movements.values())
        if abs(sd - a.header_debe) > TOL or abs(sh - a.header_haber) > TOL:
            mism.append(code)
    checks.append(
        Check(
            "totales_cuenta",
            "Los totales de cada cuenta coinciden con sus movimientos",
            "ok" if not mism else "warn",
            "Todo coincide." if not mism else f"{len(mism)} cuentas no coinciden: {', '.join(mism[:8])}",
        )
    )

    # 4. Saldos iniciales cuadran
    if opening:
        so = sum(v for _, v in opening.values())
        checks.append(
            Check(
                "saldos_iniciales",
                "Los saldos iniciales cuadran",
                "ok" if abs(so) <= TOL else "error",
                f"Suma de saldos iniciales {_fmt(so)}",
            )
        )
    else:
        has_bs = any(a.kind in ("activo", "pasivo", "capital") for a in accounts)
        checks.append(
            Check(
                "saldos_iniciales",
                "Hay saldos iniciales para el balance",
                "warn" if has_bs else "ok",
                f"Sin saldos iniciales: el balance arranca en cero en {months[0]}. "
                "Sube los libros de años anteriores o una balanza de saldos iniciales para que el balance sea real.",
            )
        )

    # 5. Cuentas de orden (en Odoo suelen traer descuadres de origen)
    orden = [a for a in accounts if a.kind == "orden"]
    if orden:
        last = months[-1]
        s = sum(a.closing[last] for a in orden)
        checks.append(
            Check(
                "cuentas_orden",
                "Cuentas de orden en cero",
                "ok" if abs(s) <= TOL else "warn",
                "Sin saldo." if abs(s) <= TOL else
                f"Las cuentas de orden tienen saldo {_fmt(s)} al cierre de {last}. "
                "Hay que decidir a dónde van (normalmente utilidades retenidas) en el mapeo.",
            )
        )

    # 6. Meses sin movimientos
    empty = [m for m in months if not any(abs(a.net[m]) > 0 for a in accounts)]
    if empty:
        checks.append(Check("meses_vacios", "Todos los meses tienen movimientos", "warn", "Sin movimientos: " + ", ".join(empty)))
    return tb


def trial_balance_from_dict(d: dict) -> TrialBalance:
    tb = TrialBalance(
        months=d["months"],
        accounts=[
            TBAccount(a["code"], a["name"], a["kind"], a["opening"], a["net"], a["closing"], a["debe"], a["haber"])
            for a in d["accounts"]
        ],
        has_opening=d.get("has_opening", False),
    )
    tb.checks = [Check(**c) for c in d.get("checks", [])]
    return tb
