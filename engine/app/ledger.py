"""Lectura de libros contables.

Formatos soportados en el MVP:
  * Libro mayor exportado de Odoo (CSV o XLSX): una fila de encabezado por cuenta
    (Código, Nombre, totales Debe/Haber/Balance) seguida de sus movimientos
    (Fecha, Contacto, Moneda, Debe, Haber, Balance acumulado).
  * Saldos iniciales (CSV): Código, Cuenta, Saldo  (saldo deudor positivo).

Todo lo que sale de aquí es determinista: sin IA.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Iterable

MONTH_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


@dataclass
class Account:
    code: str
    name: str
    # mes "YYYY-MM" -> [debe, haber]
    movements: dict[str, list[float]] = field(default_factory=dict)
    header_debe: float | None = None
    header_haber: float | None = None
    n_movements: int = 0

    def add(self, month: str, debe: float, haber: float) -> None:
        m = self.movements.setdefault(month, [0.0, 0.0])
        m[0] += debe
        m[1] += haber
        self.n_movements += 1


@dataclass
class Ledger:
    source: str
    company: str | None = None
    period: str | None = None
    accounts: dict[str, Account] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _num(x) -> float:
    if x is None:
        return 0.0
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace(",", "").replace("$", "")
    if s in ("", "-"):
        return 0.0
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s)
    except ValueError:
        return 0.0
    return -v if neg else v


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def _rows_from_bytes(data: bytes, filename: str) -> list[list]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        out = []
        for row in ws.iter_rows(values_only=True):
            out.append(["" if v is None else v for v in row])
        return out
    text = _decode(data)
    dialect = csv.excel
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t")
    except csv.Error:
        pass
    return list(csv.reader(io.StringIO(text), dialect))


def _month_of(v) -> str | None:
    if v is None or v == "":
        return None
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m")
    m = MONTH_RE.match(str(v).strip())
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    # dd/mm/yyyy
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", str(v).strip())
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}"
    return None


def _find_header(rows: list[list]) -> tuple[int, dict[str, int]]:
    """Busca la fila de títulos (Código, Nombre de cuenta, Fecha, ..., Debe, Haber)."""
    for i, r in enumerate(rows[:30]):
        cells = [str(c).strip().lower() for c in r]
        if any(c.startswith("cód") or c.startswith("cod") for c in cells) and "debe" in cells and "haber" in cells:
            idx = {}
            for j, c in enumerate(cells):
                if c.startswith("cód") or c.startswith("cod"):
                    idx.setdefault("code", j)
                elif "nombre" in c or c == "cuenta":
                    idx.setdefault("name", j)
                elif c == "fecha":
                    idx["date"] = j
                elif c == "contacto":
                    idx["contact"] = j
                elif c == "moneda":
                    idx["currency"] = j
                elif c == "debe":
                    idx["debe"] = j
                elif c == "haber":
                    idx["haber"] = j
                elif c in ("balance", "saldo"):
                    idx["balance"] = j
            return i, idx
    raise ValueError(
        "No encontré la fila de títulos del libro mayor (Código, Nombre de cuenta, Fecha, Debe, Haber)."
    )


def parse_odoo_ledger(data: bytes, filename: str) -> Ledger:
    rows = _rows_from_bytes(data, filename)
    ledger = Ledger(source=filename)
    # Metadatos de la primera fila: Período,...,Empresa,...
    if rows:
        first = [str(c).strip() for c in rows[0]]
        for j, c in enumerate(first[:-1]):
            if c.lower() == "empresa":
                ledger.company = first[j + 1]
            if c.lower() in ("período", "periodo"):
                ledger.period = first[j + 1]
    h, idx = _find_header(rows)
    if "date" not in idx:
        raise ValueError("El libro mayor no trae columna 'Fecha'.")
    acc: Account | None = None
    for r in rows[h + 1 :]:
        if not any(str(c).strip() for c in r):
            continue
        r = list(r) + [""] * (10 - len(r))
        code = str(r[idx["code"]]).strip()
        date = r[idx["date"]]
        if code:
            name = str(r[idx.get("name", idx["code"] + 1)]).strip()
            acc = ledger.accounts.get(code) or Account(code=code, name=name)
            acc.header_debe = (acc.header_debe or 0) + _num(r[idx["debe"]])
            acc.header_haber = (acc.header_haber or 0) + _num(r[idx["haber"]])
            ledger.accounts[code] = acc
            continue
        month = _month_of(date)
        if acc is None or month is None:
            continue
        acc.add(month, _num(r[idx["debe"]]), _num(r[idx["haber"]]))
    if not ledger.accounts:
        ledger.warnings.append("No se encontraron cuentas en el archivo.")
    return ledger


def parse_opening_balances(data: bytes, filename: str) -> dict[str, tuple[str, float]]:
    """CSV/XLSX con columnas Código, Cuenta, Saldo (deudor positivo, acreedor negativo)."""
    rows = _rows_from_bytes(data, filename)
    out: dict[str, tuple[str, float]] = {}
    start = 0
    for i, r in enumerate(rows[:10]):
        cells = [str(c).strip().lower() for c in r]
        if any(c.startswith("cód") or c.startswith("cod") for c in cells):
            start = i + 1
            break
    for r in rows[start:]:
        if len(r) < 3:
            continue
        code = str(r[0]).strip()
        if not code or not re.match(r"^\d", code):
            continue
        out[code] = (str(r[1]).strip(), _num(r[2]))
    return out


def merge_ledgers(ledgers: Iterable[Ledger]) -> Ledger:
    merged = Ledger(source=" + ".join(l.source for l in ledgers))
    for l in ledgers:
        merged.company = merged.company or l.company
        merged.warnings.extend(l.warnings)
        for code, a in l.accounts.items():
            tgt = merged.accounts.setdefault(code, Account(code=code, name=a.name))
            for m, (d, hb) in a.movements.items():
                mm = tgt.movements.setdefault(m, [0.0, 0.0])
                mm[0] += d
                mm[1] += hb
            tgt.n_movements += a.n_movements
            tgt.header_debe = (tgt.header_debe or 0) + (a.header_debe or 0)
            tgt.header_haber = (tgt.header_haber or 0) + (a.header_haber or 0)
    return merged
