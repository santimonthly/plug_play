"""Base plana de movimientos -> balanza de comprobación de un mes (FORMAT de la ruta Financiero).

Un renglón por movimiento, con su cuenta en cada renglón: es como dejan los financieros sus hojas "BD-…" y
"BD Auxiliar", y como exportan el detalle algunos sistemas. Columnas que busca: cuenta, fecha, cargos y abonos;
si vienen, también nombre, tipo y saldo.

Saldos iniciales, en este orden:
  1. renglones marcados como saldo inicial en la columna Tipo (SALDOINI, Saldo inicial);
  2. si no hay, la columna Saldo: el saldo que corre dice de dónde partió cada cuenta;
  3. si tampoco, no hay saldos: el Estado de Resultados sale bien y el Balance no.

  python3 base_plana.py "Consolidado.xlsx" --hoja "BD Auxiliar 2025"
  python3 financiero.py "Consolidado.xlsx" --hoja "BD Auxiliar 2025" --mes 2025-06
"""
import datetime, re, sys
import balanza
from balanza import numero, plano

CUENTA = ("CTA NUM", "NO. CUENTA", "NO CUENTA", "NUM. CUENTA", "CODIGO", "CUENTA")     # primero los rótulos que no dejan duda
NOMBRE = ("NOMBRE", "NOMBRE CUENTA", "NOMBRE DE LA CUENTA", "DESCRIPCION DE LA CUENTA")
CARGOS, ABONOS = ("CARGOS", "CARGO", "DEBE"), ("ABONOS", "ABONO", "HABER")
INICIAL = ("SALDOINI", "SALDO INICIAL", "SALDO INICIAL :", "BALANCE INICIAL")
MESES = {m: i + 1 for i, m in enumerate("ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC".split())}
F_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
F_DMA = re.compile(r"^(\d{1,2})/(\d{1,2}|[A-Za-z]{3})/(\d{4})")
CODIGO = re.compile(r"^\d[\dA-Za-z]*([.\-][\dA-Za-z]+)*$")


def _mes(v):
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime("%Y-%m")
    t = str(v or "").strip()
    m = F_ISO.match(t)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = F_DMA.match(t)
    if m:
        mes = MESES.get(m.group(2).upper()) if m.group(2).isalpha() else int(m.group(2))
        return f"{m.group(3)}-{mes:02d}" if mes and 1 <= mes <= 12 else None
    return None


def _columnas(fila):
    h = [plano(c) for c in fila]
    def una(opciones):
        return next((h.index(x) for x in opciones if x in h), None)
    col = {"cuenta": una(CUENTA), "fecha": una(("FECHA",)), "cargos": una(CARGOS), "abonos": una(ABONOS)}
    if None in col.values():
        return None
    col["nombre"] = una(NOMBRE)
    if col["nombre"] is None and h[col["cuenta"]] != "CUENTA" and "CUENTA" in h:      # "CTA Num" y, al lado, "CUENTA" con el nombre
        col["nombre"] = h.index("CUENTA")
    col["tipo"], col["saldo"] = una(("TIPO",)), una(("SALDO",))
    return col


def encabezado(filas):
    """(renglón, columnas) del encabezado, o (None, None) si la hoja no es una base plana de movimientos."""
    for i, f in enumerate(filas[:20]):
        col = _columnas(f)
        if col:
            return i, col
    return None, None


def es_base_plana(filas):
    i, col = encabezado(filas)
    if i is None:
        return False
    datos = [f for f in filas[i + 1:i + 200] if len(f) > max(col["cuenta"], col["fecha"])]
    con_cuenta = sum(1 for f in datos if CODIGO.match(_codigo(f[col["cuenta"]])) and _mes(f[col["fecha"]]))
    return con_cuenta >= max(3, 0.6 * len(datos))


def _codigo(v):
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v if v is not None else "").strip()


def _abrir(ruta, hoja=None):
    if str(ruta).lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
        if hoja and hoja not in wb.sheetnames:
            raise ValueError(f"El archivo no tiene la hoja {hoja}. Tiene: {', '.join(wb.sheetnames)}")
        for n in ([hoja] if hoja else wb.sheetnames):
            ws = wb[n]
            ws.reset_dimensions()
            filas = [list(f) for f in ws.iter_rows(values_only=True)]
            if hoja or es_base_plana(filas[:400]):
                return filas
        raise ValueError("Ninguna hoja es una base de movimientos (cuenta, fecha, cargos y abonos).")
    import csv
    for cod in ("utf-8-sig", "latin-1"):
        try:
            with open(ruta, encoding=cod, newline="") as f:
                return list(csv.reader(f))
        except UnicodeDecodeError:
            continue
    raise ValueError(f"No pude leer {ruta}")


def leer(ruta, hoja=None):
    """Devuelve (nombres, movimientos, saldos, info). movimientos[cuenta][mes] = [cargos, abonos]; saldos con signo
    deudor al arranque de la base. info: 'lineas', 'meses', 'saldos' ('renglones', 'saldo corrido' o 'no trae'), 'avisos'."""
    filas = ruta if isinstance(ruta, list) else _abrir(ruta, hoja)
    enc, col = encabezado(filas)
    if enc is None:
        raise ValueError("No encontré las columnas de cuenta, fecha, cargos y abonos: ¿es una base de movimientos?")
    ancho = max(v for v in col.values() if v is not None)
    nombres, mov, iniciales, corridos, lineas = {}, {}, {}, {}, 0
    for f in filas[enc + 1:]:
        if len(f) <= ancho:
            f = list(f) + [None] * (ancho + 1 - len(f))
        cuenta = _codigo(f[col["cuenta"]])
        if not CODIGO.match(cuenta):
            continue
        cargo, abono = numero(f[col["cargos"]]) or 0.0, numero(f[col["abonos"]]) or 0.0
        if col["nombre"] is not None and str(f[col["nombre"]] or "").strip():
            nombres.setdefault(cuenta, str(f[col["nombre"]]).strip())
        nombres.setdefault(cuenta, "")
        mov.setdefault(cuenta, {})
        if col["tipo"] is not None and plano(f[col["tipo"]]) in INICIAL:
            iniciales[cuenta] = iniciales.get(cuenta, 0.0) + cargo - abono
            continue
        mes = _mes(f[col["fecha"]])
        if mes is None:
            continue
        par = mov[cuenta].setdefault(mes, [0.0, 0.0])
        par[0] += cargo; par[1] += abono
        lineas += 1
        if col["saldo"] is not None and numero(f[col["saldo"]]) is not None:
            corridos.setdefault(cuenta, []).append((cargo - abono, numero(f[col["saldo"]])))
    if not mov:
        raise ValueError("La base no trae movimientos con cuenta y fecha.")
    info = {"lineas": lineas, "meses": sorted({m for c in mov.values() for m in c}), "avisos": []}
    segs = {k: balanza.segmentos(k) for k in mov}
    if iniciales:
        info["saldos"] = "renglones"
        # una cuenta de mayor que trae su saldo inicial junto con el de sus subcuentas: se quita para no contarlo dos veces
        dobles = [k for k in iniciales if not mov[k] and any(o != k and segs[o][:len(segs[k])] == segs[k] for o in iniciales)]
        for k in dobles:
            del iniciales[k], mov[k], nombres[k]
        if dobles:
            info["avisos"].append(f"{len(dobles)} cuentas de mayor traían su saldo inicial repetido con el de sus subcuentas: no se cuentan.")
        saldos = iniciales
    elif corridos:
        info["saldos"] = "saldo corrido"
        saldos, dudosas = {}, []
        for cuenta, pasos in corridos.items():
            # ¿el saldo sube con los cargos (deudora) o con los abonos (acreedora)?
            d = sum(1 for (m0, s0), (m1, s1) in zip(pasos, pasos[1:]) if abs(m1) >= 0.005 and abs(s0 + m1 - s1) < 0.015)
            a = sum(1 for (m0, s0), (m1, s1) in zip(pasos, pasos[1:]) if abs(m1) >= 0.005 and abs(s0 - m1 - s1) < 0.015)
            if d == a:                                # un solo movimiento, o no se distingue: por el tipo de cuenta
                signo = -1 if cuenta[0] in "234" else 1
                dudosas.append(cuenta)
            else:
                signo = 1 if d > a else -1
            neto, saldo = pasos[0]
            saldos[cuenta] = signo * saldo - neto     # saldo deudor antes del primer movimiento
        if dudosas:
            info["avisos"].append(f"En {len(dudosas)} cuentas con un solo movimiento el saldo inicial se dedujo por el tipo de cuenta.")
        info["avisos"].append("Los saldos iniciales salen del saldo que corre en cada cuenta: las cuentas sin movimiento en el periodo no vienen.")
    else:
        info["saldos"] = "no trae"
        saldos = {}
        info["avisos"].append("La base no trae saldos iniciales: el Estado de Resultados sale bien, el Balance no. Usa --saldos.")
    return nombres, mov, saldos, info


def balanza_del_mes(nombres, mov, mes, saldos=None, nombres_saldos=None):
    """Como la del libro de Odoo, y además: si una cuenta con movimientos propios tiene otras debajo de su código,
    lo suyo va en una subcuenta propia y la cuenta queda como la suma de todas."""
    import mayor
    filas = mayor.balanza_del_mes(nombres, mov, mes, saldos, nombres_saldos)
    segs = {f[0]: balanza.segmentos(f[0]) for f in filas}
    por_primero = {}
    for k, sg in segs.items():
        por_primero.setdefault(sg[0], []).append(k)
    salida = []
    for f in filas:
        sg = segs[f[0]]
        debajo = [o for o in por_primero[sg[0]] if o != f[0] and segs[o][:len(sg)] == sg]
        if debajo:
            suyas = [f] + [g for g in filas if g[0] in debajo]
            salida.append([f[0], f[1]] + [round(sum(g[i] for g in suyas), 2) for i in (2, 3, 4, 5)])
            salida.append([f[0] + "-PROPIA"] + f[1:])
        else:
            salida.append(f)
    return sorted(salida, key=lambda f: f[0])


def revisar(mov, saldos, info):
    cargos = sum(p[0] for c in mov.values() for p in c.values())
    abonos = sum(p[1] for c in mov.values() for p in c.values())
    r = [("Cargos = Abonos en todo el periodo", abs(cargos - abonos) < 1, f"{cargos:,.2f} / {abonos:,.2f}")]
    if info["saldos"] != "no trae":
        r.append(("Los saldos iniciales cuadran", abs(sum(saldos.values())) < 1, f"diferencia {sum(saldos.values()):,.2f}"))
    return r


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("archivo")
    p.add_argument("--hoja")
    a = p.parse_args()
    try:
        nombres, mov, saldos, info = leer(a.archivo, a.hoja)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    print(f"{len(nombres)} cuentas, {info['lineas']:,} movimientos, de {info['meses'][0]} a {info['meses'][-1]}. Saldos iniciales: {info['saldos']}.")
    for nombre, ok, detalle in revisar(mov, saldos, info):
        print(f"  {'OK  ' if ok else 'OJO '} {nombre}: {detalle}")
    for aviso in info["avisos"]:
        print("  " + aviso)


if __name__ == "__main__":
    main()
