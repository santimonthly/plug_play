"""Puente entre el Lector de formatos de los agentes y la balanza mensual del motor.

El cliente sube su contabilidad como la tenga (balanza de un mes, libro mayor o auxiliar de CONTPAQi,
Aspel COI, Odoo, QuickBooks, balanzas con meses en columnas, estados financieros por mes...). El Lector
reconoce el formato y saca la balanza de cada mes; aquí se juntan esos meses en el `TrialBalance` que
usa el modelo. Todo es código: sin IA.

Convención del motor: saldo deudor positivo. Se usan solo las cuentas de último nivel (las que no tienen
subcuentas) para no contar dos veces; las de nivel superior sirven para heredar el mapeo.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import sys
from pathlib import Path

AGENTES = Path(__file__).resolve().parent.parent / "agentes"
if str(AGENTES) not in sys.path:
    sys.path.insert(0, str(AGENTES))

import balanza  # noqa: E402
import formatos  # noqa: E402

from .trial_balance import TBAccount, Check, TrialBalance, TOL, account_kind  # noqa: E402

MESES = {m: i + 1 for i, m in enumerate(
    "ENERO FEBRERO MARZO ABRIL MAYO JUNIO JULIO AGOSTO SEPTIEMBRE OCTUBRE NOVIEMBRE DICIEMBRE".split())}
MESES_CORTOS = {**{k[:3]: v for k, v in MESES.items()}, "SET": 9, "JAN": 1, "APR": 4, "AUG": 8, "DEC": 12}


class LectorError(ValueError):
    """El archivo no se pudo leer; el mensaje es para el cliente."""


# ------------------------------------------------------------------ qué meses trae un archivo
def _mes_en_texto(texto: str) -> str | None:
    """Último mes que aparece en un texto: 2026-03, 31/03/2026, 'Marzo 2026', 'mar-26', 'Al 31 de marzo de 2026'."""
    t = balanza.plano(texto or "")
    t = re.sub(r"\bFECHA\s*:\s*\S+", " ", t)        # "Fecha: 15/Jul/2025" es cuándo se imprimió, no el periodo
    hallados = []
    for m in re.finditer(r"(?<![\d.,])(20\d\d)[-_/.](0[1-9]|1[0-2])\b", t):   # no dentro de un importe: -272069.08
        hallados.append((m.start(), f"{m.group(1)}-{m.group(2)}"))
    for m in re.finditer(r"\b(\d{1,2})[/-](0?[1-9]|1[0-2])[/-](20\d\d)\b", t):
        hallados.append((m.start(), f"{m.group(3)}-{int(m.group(2)):02d}"))
    for m in re.finditer(r"PERIODOS? (?:DE )?INFORME\s+(0?[1-9]|1[0-2])\s*-\s*(0?[1-9]|1[0-2])\s+(20\d\d)", t):
        hallados.append((m.start(), f"{m.group(3)}-{int(m.group(2)):02d}"))     # SAP: "Períodos informe 04-04 2025"
    for m in re.finditer(r"\b([A-Z]{3,10})\.?\s*(?:DE(?:L)?\s+)?[-/ ]?\s*(20\d\d|\d\d)\b", t):
        nombre, anio = m.group(1), m.group(2)
        num = MESES.get(nombre) or MESES_CORTOS.get(nombre[:3]) if (nombre in MESES or len(nombre) == 3) else None
        if num:
            anio = anio if len(anio) == 4 else "20" + anio
            hallados.append((m.start(), f"{anio}-{num:02d}"))
    return max(hallados)[1] if hallados else None


def _libro(ruta: str) -> list[tuple[str, list]]:
    import censo
    return [(n, _de_odoo(f) or f) for n, f in censo.libro(ruta) if any(any(formatos._t(c) for c in x) for x in f)]


CON_NOMBRE = re.compile(r"^(\d{3,}(?:[.\-]\d+)*)\s+(.+)$")


def _de_odoo(filas: list) -> list | None:
    """Balanza de comprobación de Odoo: código y nombre en la misma celda ("101.01.02 Caja Administración") y tres
    pares Débito/Crédito (balance inicial, periodo, balance final). Se pasa a la forma de siempre (cuenta, nombre,
    saldo inicial, cargos, abonos, saldo final, con signo deudor). Los grupos de un dígito ("1 Activos") se quitan:
    repiten la suma de sus cuentas de mayor. None si la hoja no es de estas."""
    enc = next((i for i, f in enumerate(filas[:12])
                if {"BALANCE INICIAL", "BALANCE FINAL"} <= {balanza.plano(c) for c in f if formatos._t(c)}), None)
    if enc is None:
        return None
    dc = next((i for i in range(enc + 1, min(enc + 4, len(filas)))
               if sum(1 for c in filas[i] if balanza.plano(c) in ("DEBITO", "CREDITO", "DEBE", "HABER")) >= 6), None)
    if dc is None:
        return None
    cols = [j for j, c in enumerate(filas[dc]) if balanza.plano(c) in ("DEBITO", "CREDITO", "DEBE", "HABER")][:6]
    periodo = " ".join(formatos._t(c) for j, c in enumerate(filas[enc]) if j not in (cols[0], cols[4]) and formatos._t(c))
    salida = [[f"Balanza de comprobación {periodo}"], ["Cuenta", "Nombre", "Saldo inicial", "Cargos", "Abonos", "Saldo final"]]
    for f in filas[dc + 1:]:
        m = CON_NOMBRE.match(formatos._t(f[0]) if f else "")
        if not m:
            continue                                   # grupos de un dígito, "(Sin grupo)", "Total"
        v = [balanza.numero(f[j]) if j < len(f) else 0.0 for j in cols]
        v = [x if isinstance(x, float) else 0.0 for x in v]
        salida.append([m.group(1), m.group(2).strip(), v[0] - v[1], v[2], v[3], v[4] - v[5]])
    return salida if len(salida) > MIN_CUENTAS else None


def _mes_de_balanza(filas: list, nombre: str) -> str | None:
    """El mes de una balanza de un solo mes. Si la hoja se llama como un mes ("ENE25", "Marzo 2026"), ese manda: en los
    archivos de trabajo el encabezado suele venir copiado de otra hoja. Si no, el del encabezado del reporte y, al
    final, el del nombre del archivo."""
    es_hoja = bool(nombre) and "/" not in nombre and not re.search(r"\.(xls[xmb]?|csv|txt)$", nombre, re.I)
    if es_hoja and _mes_en_texto(nombre):
        return _mes_en_texto(nombre)
    for f in filas[:12]:
        for c in f:
            if isinstance(c, (_dt.date, _dt.datetime)):
                return f"{c.year}-{c.month:02d}"
        mes = _mes_en_texto(" ".join(str(c) for c in f if c not in (None, "")))
        if mes:
            return mes
    return _mes_en_texto(os.path.splitext(os.path.basename(nombre or ""))[0])


MULTIMES = ("mayor_odoo", "mayor_contpaqi", "auxiliar_contpaqi", "auxiliar_coi", "base_plana", "balanzas_por_mes",
            "estados_por_mes")
MIN_CUENTAS = 15      # una "balanza" con menos cuentas es un resumen, no la contabilidad


def _meses_de(formato: str, filas: list, ruta: str) -> list[str]:
    meses: list = []
    if formato == "mayor_odoo":
        import mayor
        _, mov, _ = mayor.leer_mayor(filas)
        meses = sorted({m for c in mov.values() for m in c})
    elif formato in ("mayor_contpaqi", "auxiliar_contpaqi", "auxiliar_coi"):
        import auxiliar_coi
        import contpaqi
        _, info = (auxiliar_coi if formato == "auxiliar_coi" else contpaqi).leer(filas)
        meses = list(info.get("meses") or [])
    elif formato in ("base_plana", "modelo_eeff"):
        import base_plana
        _, _, _, info = base_plana.leer(filas)
        meses = list(info.get("meses") or [])
    elif formato == "balanzas_por_mes":
        _, meses, _ = formatos.leer_por_mes(filas)
        meses = list(meses)[1:] or list(meses)       # el primer mes solo da el saldo anterior
    elif formato == "estados_por_mes":
        import estados_codigo
        import estados_mes
        if estados_codigo._de_un_archivo(ruta):
            _, meses, _, _ = estados_codigo.juntar(ruta)
        else:
            _, meses, _ = estados_mes.juntar(ruta)
    return sorted({m for m in meses if re.match(r"^\d{4}-\d{2}$", str(m))})


def _sueltas(hallados, ruta) -> tuple[list[dict], list[str]]:
    partes, sin_mes = {}, []
    for hoja, formato, filas in hallados:
        if formato != "balanza_mensual":
            continue
        try:
            n = len(balanza.leer(filas))
        except Exception:
            continue
        if n < MIN_CUENTAS:
            continue
        mes = _mes_de_balanza(filas, hoja) or (_mes_de_balanza([], ruta) if len(hallados) == 1 else None)
        if mes:
            partes[mes] = {"hoja": hoja, "formato": formato, "filas": filas, "meses": [mes]}
        else:
            sin_mes.append(hoja or os.path.basename(ruta))
    return [partes[m] for m in sorted(partes)], sin_mes


def _multimes(hallados, ruta) -> list[dict]:
    """La hoja de varios meses más grande o, si el libro trae un reporte por año en hojas separadas (2024, 2025, 2026),
    esas hojas juntas: se usa la lectura en la que cuadran más meses. Pasa con los archivos de trabajo, que además
    traen una hoja con todo pegado: ahí cada año vuelve a empezar con su saldo inicial y leída de corrido no cuadra."""
    cands = []
    for hoja, formato, filas in sorted([h for h in hallados if h[1] in MULTIMES], key=lambda h: -len(h[2])):
        try:
            meses = _meses_de(formato, filas, ruta)
        except Exception:
            continue
        if meses:
            cands.append({"hoja": hoja, "formato": formato, "filas": filas, "meses": meses})
    if not cands:
        return []
    mayor = [cands[0]]
    juntas, usados = [], set()
    for c in sorted(cands, key=lambda c: (len(c["meses"]), c["meses"][0])):     # las piezas chicas primero
        if not usados & set(c["meses"]):
            juntas.append(c)
            usados |= set(c["meses"])
    if len(juntas) > 1 and len(usados) >= len(mayor[0]["meses"]):
        juntas.sort(key=lambda c: c["meses"][0])
        if _cuadran(juntas, ruta) > _cuadran(mayor, ruta):
            return juntas
    return mayor


def _cuadran(partes, ruta) -> int:
    """Cuántos meses de esta lectura cuadran (cargos = abonos y saldos en cero)."""
    n = 0
    for parte in partes:
        for mes in parte["meses"]:
            try:
                cuentas, _ = balanza_del_mes(parte, ruta, mes)
                n += all(ok for _, ok, _ in balanza.revisar(cuentas)[:2])
            except Exception:
                pass
    return n


def partes_del_archivo(ruta: str) -> list[dict]:
    """Qué se va a leer de un archivo: [{hoja, formato, filas, meses}].

    Un libro puede traer un reporte de varios meses (libro mayor, auxiliar, base de pólizas, balanzas con un mes
    por columna) o una balanza por hoja. Si trae las dos cosas, se usa la lectura en la que cuadran más meses."""
    hallados = [(n, formatos._una_hoja(n, f[:400]), f) for n, f in _libro(ruta)]
    varios = _multimes(hallados, ruta)
    sueltas, sin_mes = _sueltas(hallados, ruta)
    if varios and sueltas:
        return varios if _cuadran(varios, ruta) >= _cuadran(sueltas, ruta) else sueltas
    if varios or sueltas:
        return varios or sueltas
    if sin_mes:
        raise LectorError("Es una balanza de comprobación, pero no encontré de qué mes es. Agrega el mes al nombre "
                          "del archivo o de la hoja (por ejemplo balanza_2026-03) y vuelve a subirla.")
    otros = sorted({formatos.FORMATOS[h[1]][0] for h in hallados if h[1] != "desconocido"})
    if otros:
        raise LectorError(f"Reconocí el archivo como «{otros[0]}», pero no trae la contabilidad completa. Sube la "
                          "balanza de comprobación, el libro mayor o el auxiliar que exporta tu sistema contable.")
    titulos = {balanza.plano(c) for _, _, f in hallados for x in f[:8] for c in x[:3] if formatos._t(c)} | \
              {balanza.plano(h[0]) for h in hallados}
    if any(t.startswith(("ESTADO DE RESULTADOS", "BALANCE GENERAL", "BALANCE", "ESTADO DE POSICION")) for t in titulos):
        raise LectorError("Es un estado financiero ya armado (balance o estado de resultados): trae los totales, pero no "
                          "los movimientos de cada mes. Sube la balanza de comprobación o el libro mayor del mismo periodo.")
    raise LectorError("No reconocí el formato de este archivo. Sube la balanza de comprobación, el libro mayor "
                      "o el auxiliar que exporta tu sistema contable.")


# ------------------------------------------------------------------ balanza de cada mes
def balanza_del_mes(parte: dict, ruta: str, mes: str) -> tuple[list[dict], list[str]]:
    """Cuentas leídas por `balanza.leer` para ese mes, más las notas del Lector."""
    fuente = ruta if parte["formato"] == "estados_por_mes" else [list(f) for f in parte["filas"]]
    rb, _, notas = formatos.a_balanza(fuente, mes, None, parte["hoja"] if fuente is ruta else None)
    return balanza.leer(rb), list(notas or [])


def leer_archivos(rutas: list[str]) -> tuple[TrialBalance, list[str], dict]:
    """Lee todos los archivos y arma la balanza mensual. Devuelve (balanza, notas, extra).

    Si dos archivos traen el mismo mes, gana el último que se subió."""
    por_mes: dict[str, list[dict]] = {}
    notas: list[str] = []
    errores: list[str] = []
    formatos_vistos = []
    for ruta in rutas:
        nombre = os.path.basename(ruta)
        try:
            partes = partes_del_archivo(ruta)
        except LectorError as e:
            errores.append(f"{nombre}: {e}")
            continue
        except Exception as e:  # un lector que truena es un archivo que no sabemos leer
            errores.append(f"{nombre}: no pude leer el archivo ({type(e).__name__}).")
            continue
        meses_archivo, fallidos = [], []
        for parte in partes:
            for mes in parte["meses"]:
                try:
                    cuentas, n = balanza_del_mes(parte, ruta, mes)
                except Exception as e:
                    fallidos.append(f"{mes} ({type(e).__name__})")
                    continue
                por_mes[mes] = cuentas
                meses_archivo.append(mes)
                notas += [f"{nombre} · {mes}: {x}" for x in n if not x.startswith("Formato reconocido")]
        if not meses_archivo:
            errores.append(f"{nombre}: no pude armar la balanza de ningún mes ({', '.join(fallidos[:3])}).")
            continue
        if fallidos:
            notas.append(f"{nombre}: no se pudo armar {len(fallidos)} mes(es) y se omitieron: {', '.join(fallidos[:6])}.")
        desc = formatos.FORMATOS[partes[0]["formato"]][0]
        formatos_vistos.append(desc)
        meses_archivo.sort()
        notas.insert(0, f"{nombre}: {desc}, {meses_archivo[0]} a {meses_archivo[-1]} ({len(meses_archivo)} meses).")
    if not por_mes:
        # ningún archivo sirvió: se explica el primero (con uno solo, es exactamente su problema)
        raise LectorError(errores[0] if errores else "No encontré ningún mes con información.")
    for e in errores:                     # p. ej. el balance o el estado de resultados que vienen junto con la balanza
        notas.append(f"Se omitió {e}")
    completados = _completar_sin_movimiento(por_mes)
    por_mes, omitidos = _tramo_que_cuadra(por_mes)
    tb = _a_trial_balance(por_mes)
    completados = {m: v for m, v in completados.items() if m in por_mes}
    if completados:
        ej = max(completados)
        tb.checks.insert(0, Check("sin_movimiento", "Cuentas que no vienen en el reporte", "warn",
                                  f"El reporte se imprimió solo con las cuentas que tuvieron movimiento, así que faltan las que no se "
                                  f"movieron (casi siempre capital y activo fijo). Su saldo neto ({completados[ej]:,.2f} en {ej}) quedó "
                                  f"en un renglón aparte para que el balance cuadre; el estado de resultados no cambia. Para el balance "
                                  f"completo, sube la balanza de comprobación del mismo periodo."))
    if omitidos:
        tb.checks.insert(0, Check("tramo", "Meses usados", "warn",
                                  f"Se usaron {tb.months[0]} a {tb.months[-1]}, el tramo más largo de meses que cuadran. "
                                  f"No cuadran y se dejaron fuera: {', '.join(omitidos[:8])}" + ("…" if len(omitidos) > 8 else "")
                                  + ". Sube de nuevo esos meses corregidos para incluirlos."))
    return tb, notas, {"cuentas_ultimo_mes": por_mes[max(por_mes)], "formatos": formatos_vistos, "omitidos": omitidos}


SIN_MOVIMIENTO = {"1999": "Activos sin movimiento en el periodo (no vienen en el reporte)",
                  "3998": "Capital y pasivos sin movimiento en el periodo (no vienen en el reporte)"}


def _completar_sin_movimiento(por_mes: dict[str, list[dict]]) -> dict[str, float]:
    """Libros mayores impresos solo con las cuentas que se movieron: los cargos cuadran con los abonos, pero a los
    saldos les falta lo mismo al inicio y al final del mes (las cuentas quietas). Esa diferencia va en un renglón
    aparte, en el activo o en el capital según su signo, para que el balance cuadre. Devuelve {mes: saldo agregado}."""
    hechos = {}
    for mes, cuentas in por_mes.items():
        revs = balanza.revisar(cuentas)
        if len(revs) < 2 or not revs[0][1] or revs[1][1]:
            continue                       # o cargos ≠ abonos (otro problema) o ya cuadra
        mayores = [c for c in cuentas if not c.get("padre")]
        final = sum(c["saldo_deudor"] for c in mayores)
        inicial = sum((c["si"] if c.get("naturaleza", "D") == "D" else -c["si"]) for c in mayores)
        tol = balanza.tolerancia(cuentas)
        if abs(final - inicial) >= tol or any(c["codigo"] in SIN_MOVIMIENTO for c in cuentas):
            continue                       # la diferencia cambió en el mes: no es una cuenta quieta
        codigo = "1999" if final < 0 else "3998"
        cuentas.append({"codigo": codigo, "nombre": SIN_MOVIMIENTO[codigo], "seg": (codigo,), "sangria": 0,
                        "si": -final, "cargos": 0.0, "abonos": 0.0, "sf": -final, "nivel": 1, "padre": None, "hoja": True,
                        "mayor": codigo, "tipo": "balance", "naturaleza": "D", "saldo_deudor": -final, "resultado_mes": 0.0,
                        "creada_por_lector": True})
        hechos[mes] = -final
    return hechos


def _tramo_que_cuadra(por_mes: dict[str, list[dict]]) -> tuple[dict[str, list[dict]], list[str]]:
    """Si algunos meses no cuadran, se usa el tramo más largo de meses seguidos que sí cuadran (el más reciente
    si hay empate). Si ninguno cuadra, se deja todo y la validación lo reporta."""
    meses = _meses_seguidos(sorted(por_mes))
    ok = {m: m in por_mes and all(o for _, o, _ in balanza.revisar(por_mes[m])[:2]) for m in meses}
    if all(ok[m] for m in por_mes):
        return por_mes, []
    mejor, actual = [], []
    for m in meses:
        actual = actual + [m] if ok[m] else []
        if len(actual) >= len(mejor):
            mejor = actual
    if not mejor:
        return por_mes, []
    omitidos = [m for m in sorted(por_mes) if m not in mejor and not ok.get(m)]
    fuera = [m for m in sorted(por_mes) if m not in mejor]
    return {m: por_mes[m] for m in mejor}, omitidos or fuera


def _meses_seguidos(meses: list[str]) -> list[str]:
    a, b = meses[0], meses[-1]
    out, (y, m) = [], map(int, a.split("-"))
    y, m = int(a[:4]), int(a[5:])
    while f"{y}-{m:02d}" <= b:
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _propias(cuentas: list[dict]) -> dict[str, dict]:
    """Lo que es de cada cuenta y no de sus subcuentas. Una cuenta sin subcuentas es toda suya; una con subcuentas
    se queda solo con la diferencia, si la hay (cuando el reporte trae la cuenta mayor con más que sus partes).
    Así la suma de todo es igual a la de las cuentas de primer nivel y el balance cuadra igual que la balanza."""
    hijas: dict[str, list[dict]] = {}
    for c in cuentas:
        if c.get("padre"):
            hijas.setdefault(c["padre"], []).append(c)
    out = {}
    vistas: dict[str, int] = {}
    for c in cuentas:
        n = vistas[c["codigo"]] = vistas.get(c["codigo"], 0) + 1
        if n > 1:                     # el mismo código dos veces en el reporte: son dos renglones distintos
            out[f"{c['codigo']} ({n})"] = {**c, "codigo": f"{c['codigo']} ({n})"}
            continue
        sub = hijas.get(c["codigo"])
        if not sub:
            out[c["codigo"]] = c
            continue
        resto = {k: float(c[k]) - sum(float(h[k]) for h in sub) for k in ("cargos", "abonos", "saldo_deudor")}
        if any(abs(v) >= 0.5 for v in resto.values()):
            out[c["codigo"]] = {**c, **resto}
    return out


def _a_trial_balance(por_mes: dict[str, list[dict]]) -> TrialBalance:
    """Junta las balanzas de cada mes. Cada mes se toma con sus propias cuentas de último nivel: si una cuenta
    tiene subcuentas ese mes, su saldo está en ellas y aquí va en cero."""
    meses = _meses_seguidos(sorted(por_mes))
    nombres: dict[str, str] = {}
    padres: dict[str, str | None] = {}
    hoja_del_mes: dict[str, dict[str, dict]] = {}       # mes -> código -> cuenta de último nivel
    completo: dict[str, bool] = {}                       # el mes cuadra: lo que no se imprimió tiene saldo cero
    for mes, cuentas in por_mes.items():
        hoja_del_mes[mes] = _propias(cuentas)
        for cod, c in hoja_del_mes[mes].items():
            nombres[cod] = c["nombre"]
        completo[mes] = all(ok for _, ok, _ in balanza.revisar(cuentas)[:2])
        for c in cuentas:
            nombres[c["codigo"]] = c["nombre"]
            padres.setdefault(c["codigo"], c.get("padre"))
    codigos = sorted({cod for d in hoja_del_mes.values() for cod in d})
    primero = meses[0]
    accounts = []
    for cod in codigos:
        net, closing = {}, {}
        prev = None
        opening = 0.0
        debe = haber = 0.0
        for mes in meses:
            c = hoja_del_mes.get(mes, {}).get(cod)
            if c is None:
                net[mes] = 0.0
                if mes in por_mes and (completo[mes] or any(x["codigo"] == cod for x in por_mes[mes])):
                    closing[mes] = 0.0          # el mes vino completo (o la cuenta tiene subcuentas): sin saldo aquí
                else:
                    closing[mes] = prev or 0.0  # el mes no vino o la cuenta no se imprimió: conserva su saldo
                prev = closing[mes]
                continue
            mov = float(c["cargos"]) - float(c["abonos"])
            fin = float(c["saldo_deudor"])
            if mes == primero:
                opening = fin - mov
            net[mes] = mov
            closing[mes] = fin
            debe += float(c["cargos"])
            haber += float(c["abonos"])
            prev = fin
        accounts.append(TBAccount(code=cod, name=nombres[cod], kind=_tipo(cod, por_mes), opening=opening,
                                  net=net, closing=closing, debe=debe, haber=haber))
    tb = TrialBalance(months=meses, accounts=accounts, has_opening=True)
    tb.checks = _revisiones(tb, por_mes)
    tb.parents = padres  # para heredar el mapeo de la cuenta mayor
    return tb


def _tipo(cod: str, por_mes) -> str:
    cod = re.sub(r" \(\d+\)$", "", cod)
    for cuentas in por_mes.values():
        for c in cuentas:
            if c["codigo"] == cod:
                if c.get("tipo") == "orden":
                    return "orden"
                if c.get("tipo") == "resultados":
                    return "resultados"
                k = account_kind(cod)
                return k if k != "resultados" else ("activo" if c.get("naturaleza") == "D" else "pasivo")
    return account_kind(cod)


def _revisiones(tb: TrialBalance, por_mes) -> list[Check]:
    checks = []
    faltan = [m for m in tb.months if m not in por_mes]
    if faltan:
        checks.append(Check("meses", "Meses completos", "warn",
                            f"Faltan {len(faltan)} meses entre el primero y el último ({', '.join(faltan[:6])}"
                            + ("…" if len(faltan) > 6 else "") + "): esos meses quedan sin movimiento."))
    else:
        checks.append(Check("meses", "Meses completos", "ok", f"{len(tb.months)} meses seguidos ({tb.months[0]} a {tb.months[-1]})."))
    malos = []
    for mes, cuentas in sorted(por_mes.items()):
        for nombre, ok, detalle in balanza.revisar(cuentas)[:2]:
            if not ok:
                malos.append(f"{mes}: {nombre} ({detalle})")
    if malos:
        checks.append(Check("cuadre", "La balanza cuadra cada mes", "error",
                            f"No cuadran {len(malos)} revisiones. " + " · ".join(malos[:3])))
    else:
        checks.append(Check("cuadre", "La balanza cuadra cada mes", "ok", "Cargos = abonos y los saldos suman cero en todos los meses."))
    for i, mes in enumerate(tb.months):
        total = sum(a.closing[mes] for a in tb.accounts)
        tol = max(TOL, 1.0, balanza.tolerancia(por_mes[mes]) if mes in por_mes else 0.0)   # archivos redondeados a pesos
        if abs(total) > tol:
            checks.append(Check("saldos", "Activo = Pasivo + Capital + Resultados", "error",
                                f"En {mes} los saldos no suman cero (diferencia {total:,.2f})."))
            break
    else:
        checks.append(Check("saldos", "Activo = Pasivo + Capital + Resultados", "ok", "Los saldos suman cero en todos los meses."))
    return checks
