"""Libro mayor de Odoo -> balanza de comprobación de un mes (FORMAT de la ruta Financiero).

El mayor de Odoo trae solo movimientos (cuenta, fecha, contacto, debe, haber):
no trae saldos iniciales ni asiento de cierre anual. Por eso los saldos al
arranque se dan aparte, en un CSV con columnas codigo, nombre, saldo (saldo
deudor: debe menos haber acumulado; las cuentas de resultados acumulan desde
el inicio porque Odoo no las cierra).

  python3 mayor.py mayor.csv --mes 2026-10 --saldos saldos_2025-12.csv --salida balanza_2026-10.csv
"""
import argparse, csv, datetime, os, re, sys

FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}")
FECHA_DMA = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
DEBE, HABER = ("Debe", "Débito"), ("Haber", "Crédito")       # según la versión de Odoo


def _abrir(ruta, hoja=None):
    """Filas del archivo. Acepta CSV y Excel; en Excel busca la hoja que trae Debe y Haber."""
    if isinstance(ruta, list):
        return ruta
    if str(ruta).lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
        nombres = [hoja] if hoja else wb.sheetnames
        for n in nombres:
            if n not in wb.sheetnames:
                raise ValueError(f"El archivo no tiene la hoja '{n}'. Tiene: {', '.join(wb.sheetnames)}")
            ws = wb[n]
            ws.reset_dimensions()
            filas = [list(f) for f in ws.iter_rows(values_only=True)]
            if _encabezado(filas) is not None:
                return filas
        raise ValueError("Ninguna hoja trae las columnas Debe y Haber: ¿es un libro mayor de Odoo?")
    for cod in ("utf-8-sig", "latin-1"):
        try:
            with open(ruta, encoding=cod, newline="") as f:
                return list(csv.reader(f))
        except UnicodeDecodeError:
            continue
    raise ValueError(f"No pude leer {ruta}")


def _texto(v):
    return "" if v is None else str(v).strip()


def _encabezado(filas):
    return next((i for i, f in enumerate(filas[:20]) if {"Debe", "Haber"} <= {_texto(c) for c in f}
                 or {"Débito", "Crédito"} <= {_texto(c) for c in f}), None)


def _importe(v):
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    return float(str(v).replace(",", "").replace("$", "").strip() or 0)


def _mes(v):
    """'2026-10' a partir de una fecha de Excel o de un texto AAAA-MM-DD; None si no es fecha."""
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime("%Y-%m")
    t = _texto(v)
    m = FECHA_DMA.match(t)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}"
    return t[:7] if FECHA.match(t) else None


def leer_mayor(ruta, hoja=None, con_saldos=False):
    """Devuelve (nombres, movimientos, líneas): movimientos[codigo][mes] = [debe, haber].
    Con con_saldos=True agrega (saldos, totales): el "Balance inicial" que algunas versiones de Odoo traen por
    cuenta (saldo deudor: débito menos crédito) y el renglón "Total <cuenta>" para comprobar la lectura."""
    filas = _abrir(ruta, hoja)
    enc = _encabezado(filas)
    if enc is None:
        raise ValueError("No encontré las columnas Debe y Haber: ¿es un libro mayor de Odoo?")
    h = [_texto(c) for c in filas[enc]]
    nombre = next((x for x in ("Nombre de cuenta", "Nombre de la cuenta") if x in h), None)
    faltan = [x for x in ("Código", "Fecha") if x not in h] + ([] if nombre else ["Nombre de cuenta"])
    if faltan:
        raise ValueError(f"Al libro mayor le faltan columnas: {', '.join(faltan)}")
    c_cod, c_nom, c_fec = h.index("Código"), h.index(nombre), h.index("Fecha")
    c_deb, c_hab = next(h.index(x) for x in DEBE if x in h), next(h.index(x) for x in HABER if x in h)
    c_bal = h.index("Balance") if "Balance" in h else None
    nombres, mov, cuenta, lineas, saldos, totales = {}, {}, None, 0, {}, {}
    cierres = {}
    con_renglon, primeras = set(), set()               # cuentas con renglón "Balance inicial"; cuentas ya con su primer movimiento
    for f in filas[enc + 1:]:
        if len(f) <= c_hab:
            continue
        etiqueta = _texto(f[c_nom])
        if _texto(f[c_cod]):
            cuenta = _texto(f[c_cod])
            nombres[cuenta] = etiqueta
            mov.setdefault(cuenta, {})
            # el renglón de la cuenta trae su saldo al final del periodo, también cuando no tuvo movimientos
            if c_bal is not None and c_bal < len(f) and _texto(f[c_bal]) != "" and not _mes(f[c_fec]):
                cierres[cuenta] = _importe(f[c_bal])
        elif cuenta and etiqueta == "Balance inicial":
            saldos[cuenta] = saldos.get(cuenta, 0.0) + _importe(f[c_deb]) - _importe(f[c_hab])
            con_renglon.add(cuenta)
        elif cuenta and etiqueta.startswith("Total " + cuenta):
            totales[cuenta] = _importe(f[c_deb]) - _importe(f[c_hab])
            cuenta = None                        # lo que sigue son totales de grupo, no movimientos
        elif cuenta and _mes(f[c_fec]):
            if cuenta not in primeras:
                primeras.add(cuenta)
                # sin renglón de balance inicial, el saldo que corre lo delata: lo que traía antes del primer movimiento
                if cuenta not in con_renglon and c_bal is not None and c_bal < len(f) and _texto(f[c_bal]) != "":
                    antes = _importe(f[c_bal]) - (_importe(f[c_deb]) - _importe(f[c_hab]))
                    if abs(antes) >= 0.005:
                        saldos[cuenta] = round(antes, 2)
            celda = mov[cuenta].setdefault(_mes(f[c_fec]), [0.0, 0.0])
            celda[0] += _importe(f[c_deb])
            celda[1] += _importe(f[c_hab])
            lineas += 1
    # con el saldo de cierre de cada cuenta, lo que traía al empezar es el cierre menos sus movimientos. Vale más que lo
    # deducido del primer movimiento porque alcanza a las cuentas que no se movieron (un activo fijo, el capital)
    for k, cierre in cierres.items():
        if k not in con_renglon:
            antes = round(cierre - sum(d - h_ for d, h_ in mov[k].values()), 2)
            if abs(antes) >= 0.005:
                saldos[k] = antes
            else:
                saldos.pop(k, None)
    return (nombres, mov, lineas, saldos, totales) if con_saldos else (nombres, mov, lineas)


def leer_saldos(ruta):
    saldos, nombres = {}, {}
    for f in csv.DictReader(open(ruta, encoding="utf-8-sig", newline="")):
        saldos[f["codigo"].strip()] = float(f["saldo"] or 0)
        nombres[f["codigo"].strip()] = f.get("nombre", "").strip()
    return saldos, nombres


def balanza_del_mes(nombres, mov, mes, saldos=None, nombres_saldos=None):
    """Filas de balanza (código, nombre, saldo inicial, cargos, abonos, saldo final), saldos con signo deudor."""
    saldos = saldos or {}
    nombres = {**(nombres_saldos or {}), **nombres}
    filas = []
    for cod in sorted(set(nombres) | set(saldos)):
        previos = sum(d - h for m, (d, h) in mov.get(cod, {}).items() if m < mes)
        si = saldos.get(cod, 0.0) + previos
        d, h = mov.get(cod, {}).get(mes, (0.0, 0.0))
        filas.append([cod, nombres.get(cod, ""), round(si, 2), round(d, 2), round(h, 2), round(si + d - h, 2)])
    return filas


ENCABEZADO = ["Cuenta", "Nombre", "Saldo inicial", "Cargos", "Abonos", "Saldo final"]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mayor")
    p.add_argument("--mes", required=True, help="AAAA-MM")
    p.add_argument("--saldos", help="CSV con codigo, nombre, saldo al arranque del mayor")
    p.add_argument("--salida", required=True)
    p.add_argument("--hoja", help="solo Excel: nombre de la hoja; si se omite, usa la que trae Debe y Haber")
    a = p.parse_args()
    for ruta in (a.mayor, a.saldos):
        if ruta and not os.path.exists(ruta):
            sys.exit(f"No encuentro el archivo: {ruta}")
    try:
        nombres, mov, lineas = leer_mayor(a.mayor, a.hoja)
    except ValueError as e:
        sys.exit(str(e))
    meses = sorted({m for c in mov.values() for m in c})
    if a.mes not in meses:
        sys.exit(f"El mayor no trae movimientos de {a.mes}. Trae de {meses[0]} a {meses[-1]}.")
    saldos, nombres_s = leer_saldos(a.saldos) if a.saldos else ({}, {})
    filas = balanza_del_mes(nombres, mov, a.mes, saldos, nombres_s)
    with open(a.salida, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([ENCABEZADO] + filas)
    print(f"Mayor: {len(nombres)} cuentas, {lineas:,} movimientos, de {meses[0]} a {meses[-1]}")
    if not a.saldos:
        print("OJO  Sin saldos iniciales: el Estado de Resultados del mes sale bien, el Balance no.")
    print(f"Balanza de {a.mes} guardada en {a.salida}: {len(filas)} cuentas, "
          f"cargos {sum(x[3] for x in filas):,.2f} / abonos {sum(x[4] for x in filas):,.2f}")


if __name__ == "__main__":
    main()
