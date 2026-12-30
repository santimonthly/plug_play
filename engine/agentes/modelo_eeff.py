"""Lee el modelo que produce el skill de los financieros (procesador-auxiliares-eeff)
y saca la balanza de un mes, lista para armar el Input de Monthly.

El skill ya leyó, auditó y cuadró los auxiliares contra la fuente. Aquí no se vuelve
a leer el crudo: se parte de su hoja BD-{ENT} (una fila por cuenta y mes) y de su Catálogo.

  python3 modelo_eeff.py "Modelo Empresa.xlsx" --mes 2026-10 --salida datos/empresa_balanza_2026-10.csv
  python3 financiero.py datos/empresa_balanza_2026-10.csv [--mapa mapas/empresa.json] ...

Tipos de fila de la BD: SALDOINI (saldo al arranque), MOVIMIENTOS (cargos y abonos del mes),
CIERRE (traspaso de resultados a capital al 31-dic) y APERTURA (puente de migración de catálogo).
El cierre se aplica al abrir enero: diciembre muestra sus resultados antes del traspaso.
"""
import argparse, csv, datetime, sys
import balanza
from balanza import plano

COLS = {"cuenta": "CUENTA", "nombre": "NOMBRE", "fecha": "FECHA", "tipo": "TIPO", "descripcion": "DESCRIPCION",
        "cargos": "CARGOS", "abonos": "ABONOS"}
TIPOS = ("SALDOINI", "MOVIMIENTOS", "CIERRE", "APERTURA")


def _hoja(wb, empieza):
    nombre = next((n for n in wb.sheetnames if plano(n).startswith(empieza)), None)
    return wb[nombre] if nombre else None


def leer(ruta):
    """Devuelve (filas de la BD, catálogo {cuenta: (nombre, padre, nombre del padre)})."""
    import openpyxl
    wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
    hoja = _hoja(wb, "BD-")
    if hoja is None:
        raise ValueError("El archivo no tiene una hoja BD-{empresa}: ¿es un modelo del skill procesador-auxiliares-eeff?")
    hoja.reset_dimensions()
    filas = hoja.iter_rows(values_only=True)
    enc = [plano(c) for c in next(filas)]
    pos = {}
    for campo, titulo in COLS.items():
        if titulo not in enc:
            raise ValueError(f"A la hoja {hoja.title} le falta la columna {titulo.title()}.")
        pos[campo] = enc.index(titulo)
    bd = []
    for f in filas:
        if not f or f[pos["cuenta"]] is None:
            continue
        fecha = f[pos["fecha"]]
        if isinstance(fecha, datetime.datetime):
            fecha = fecha.date()
        if not isinstance(fecha, datetime.date):
            raise ValueError(f"Fecha ilegible en la cuenta {f[pos['cuenta']]}: {fecha!r}")
        tipo = plano(f[pos["tipo"]])
        if tipo not in TIPOS:
            raise ValueError(f"Tipo de fila desconocido en la BD: {f[pos['tipo']]!r}")
        bd.append({"cuenta": str(f[pos["cuenta"]]).strip(), "nombre": str(f[pos["nombre"]] or "").strip(), "fecha": fecha,
                   "tipo": tipo, "descripcion": str(f[pos["descripcion"]] or "").strip(),
                   "cargos": float(f[pos["cargos"]] or 0), "abonos": float(f[pos["abonos"]] or 0)})
    catalogo = {}
    hc = _hoja(wb, "CATALOGO")
    if hc is not None:
        hc.reset_dimensions()
        fc = hc.iter_rows(values_only=True)
        next(fc)
        for f in fc:
            if f and f[0] is not None:
                f = list(f) + [None] * 5
                catalogo[str(f[0]).strip()] = (str(f[1] or "").strip(), str(f[3] or "").strip(), str(f[4] or "").strip())
    return bd, catalogo


def meses(bd):
    return sorted({f["fecha"].strftime("%Y-%m") for f in bd if f["tipo"] == "MOVIMIENTOS"})


def balanza_del_mes(bd, catalogo, mes):
    """Filas de balanza (código, nombre, saldo inicial, cargos, abonos, saldo final), saldos con signo deudor.
    Incluye la cuenta de mayor de cada grupo, con el nombre que le dio el skill."""
    primero = datetime.date(int(mes[:4]), int(mes[5:]), 1)
    siguiente = datetime.date(primero.year + (primero.month == 12), primero.month % 12 + 1, 1)
    si, car, abo, nombres = {}, {}, {}, {}
    for f in bd:
        c = f["cuenta"]
        nombres.setdefault(c, f["nombre"])
        si.setdefault(c, 0.0); car.setdefault(c, 0.0); abo.setdefault(c, 0.0)
        if f["tipo"] == "MOVIMIENTOS" and primero <= f["fecha"] < siguiente:
            car[c] += f["cargos"]; abo[c] += f["abonos"]
        elif f["fecha"] < primero or (f["tipo"] == "APERTURA" and f["fecha"] == primero):
            si[c] += f["cargos"] - f["abonos"]      # todo lo anterior, incluidos cierres y aperturas
    filas = []
    for c in sorted(si):
        nombre = (catalogo.get(c) or (nombres[c],))[0] or nombres[c]
        filas.append([c, nombre, round(si[c], 2), round(car[c], 2), round(abo[c], 2), round(si[c] + car[c] - abo[c], 2)])
    # cuentas de mayor: el skill las deja fuera de la BD (son suma de sus subcuentas), aquí se reponen
    propios = {balanza.segmentos(f[0]) for f in filas}
    grupos = {}
    for f in filas:
        seg = balanza.segmentos(f[0])
        if len(seg) > 1 and seg[:1] not in propios:
            g = grupos.setdefault(seg[0], [seg[0], "", 0.0, 0.0, 0.0, 0.0])
            g[1] = g[1] or (catalogo.get(f[0]) or ("", "", ""))[2]
            for k in (2, 3, 4, 5):
                g[k] = round(g[k] + f[k], 2)
    return sorted(filas + list(grupos.values()), key=lambda f: f[0])


def especiales(bd):
    """Cierres, aperturas y ajustes que el skill dejó con nombre: hay que enseñarlos, no esconderlos."""
    notas = []
    for tipo in ("CIERRE", "APERTURA"):
        filas = [f for f in bd if f["tipo"] == tipo]
        for fecha in sorted({f["fecha"] for f in filas}):
            del_dia = [f for f in filas if f["fecha"] == fecha]
            notas.append(f"{tipo.title()} del {fecha:%d/%m/%Y}: {len(del_dia)} cuentas, "
                         f"{sum(f['cargos'] for f in del_dia):,.2f} en cargos.")
    for f in bd:
        if "POR ACLARAR" in plano(f["nombre"]) or "NO CUADRA" in plano(f["descripcion"]):
            notas.append(f"Cuenta técnica {f['cuenta']} {f['nombre']}: {f['abonos'] - f['cargos']:,.2f} pendiente de aclarar con contabilidad.")
    return notas


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("modelo")
    p.add_argument("--mes", help="AAAA-MM; sin esto solo muestra qué trae el modelo")
    p.add_argument("--salida")
    a = p.parse_args()
    try:
        bd, catalogo = leer(a.modelo)
    except (ValueError, FileNotFoundError) as e:
        sys.exit(str(e))
    ms = meses(bd)
    tipos = {t: sum(1 for f in bd if f["tipo"] == t) for t in TIPOS}
    print(f"Modelo: {len({f['cuenta'] for f in bd})} cuentas, meses {ms[0]} a {ms[-1]}, filas por tipo {tipos}")
    cuadre = sum(f["cargos"] - f["abonos"] for f in bd)
    print(f"  {'OK  ' if abs(cuadre) < 1 else 'OJO '} Cargos = Abonos en toda la BD: diferencia {cuadre:,.2f}")
    for n in especiales(bd):
        print(f"  NOTA {n}")
    if not a.mes:
        return
    if a.mes not in ms:
        sys.exit(f"El modelo no trae {a.mes}. Trae de {ms[0]} a {ms[-1]}.")
    if not a.salida:
        sys.exit("Falta --salida")
    from mayor import ENCABEZADO
    filas = balanza_del_mes(bd, catalogo, a.mes)
    with open(a.salida, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([ENCABEZADO] + filas)
    print(f"Balanza de {a.mes} guardada en {a.salida}: {len(filas)} cuentas")


if __name__ == "__main__":
    main()
