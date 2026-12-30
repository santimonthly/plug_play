"""Auxiliares de Aspel COI -> balanza de comprobación de un mes (FORMAT de la ruta Financiero).

El reporte trae, por cuenta, un renglón "Cuenta : 1120-001-000 Nombre" y debajo sus movimientos (tipo y
número de póliza, fecha, concepto, saldo inicial, debe, haber, saldo). Las cuentas sin movimiento traen un
solo renglón con su saldo. Los saldos vienen en la naturaleza de la cuenta, como en CONTPAQi, así que lo
demás (cuentas de mayor, naturaleza, balanza del mes, revisiones) se hace con las mismas funciones.

  python3 auxiliar_coi.py "datos/clientes/.../IMPULSORA A MAYO 2026.xlsx"
  python3 financiero.py "datos/clientes/.../IMPULSORA A MAYO 2026.xlsx" --mes 2026-05
"""
import re, sys
import contpaqi
from balanza import numero, plano

CUENTA = re.compile(r"^Cuenta\s*:\s*(\S+)\s*(.*)$")
FECHA = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
COLUMNAS = {"TIPO", "NUMERO", "FECHA", "CONCEPTO", "SALDO INICIAL", "DEBE", "HABER", "SALDO"}


def es_auxiliar(filas):
    cabeza = filas[:30]
    return any(COLUMNAS <= {plano(c) for c in f} for f in cabeza) and any(CUENTA.match(str(c).strip()) for f in cabeza for c in f[:3])


def leer(ruta):
    """Devuelve (cuentas, info) con la misma forma que contpaqi.leer."""
    filas = [[("" if c is None else c) for c in f] + [""] * 9 for f in contpaqi._filas(ruta)]
    enc = next((f for f in filas[:30] if COLUMNAS <= {plano(c) for c in f}), None)
    if enc is None:
        raise ValueError("No encontré el encabezado Tipo, Numero, Fecha, Concepto, Saldo inicial, Debe, Haber, Saldo.")
    h = [plano(c) for c in enc]
    c_fec, c_con, c_si, c_deb, c_hab, c_sal = (h.index(x) for x in ("FECHA", "CONCEPTO", "SALDO INICIAL", "DEBE", "HABER", "SALDO"))
    info = {"empresa": "", "periodo": "", "total": None, "avisos": []}
    cuentas, actual = {}, None
    for f in filas:
        m = next((CUENTA.match(str(c).strip()) for c in f[:3] if CUENTA.match(str(c).strip())), None)
        if m:
            actual = cuentas.setdefault(m.group(1), {"nombre": m.group(2).strip(), "si": None, "naturaleza": None, "mov": {},
                                                     "movimientos": 0, "total": None, "corrido": 0.0})
            continue
        if plano(f[c_con]).startswith("TOTAL DE CARGOS"):
            info["total"] = (numero(f[c_deb]) or 0.0, numero(f[c_hab]) or 0.0)
            continue
        if actual is None:
            continue
        fecha = FECHA.match(str(f[c_fec]).strip())
        debe, haber, saldo = numero(f[c_deb]) or 0.0, numero(f[c_hab]) or 0.0, numero(f[c_sal])
        if fecha:
            if actual["si"] is None:                       # el saldo inicial viene en el primer movimiento
                actual["si"] = actual["corrido"] = numero(f[c_si]) or 0.0
            mes = f"{fecha.group(3)}-{int(fecha.group(2)):02d}"
            par = actual["mov"].setdefault(mes, [0.0, 0.0])
            par[0] += debe; par[1] += haber
            actual["movimientos"] += 1
            if saldo is not None and abs(debe - haber) >= 0.005 and actual["naturaleza"] is None:
                deudora = abs(actual["corrido"] + debe - haber - saldo) < 0.015
                acreedora = abs(actual["corrido"] - debe + haber - saldo) < 0.015
                if deudora != acreedora:
                    actual["naturaleza"] = "D" if deudora else "A"
            if saldo is not None:
                actual["corrido"] = saldo
        elif str(f[c_si]).strip() != "" and saldo is not None and actual["si"] is None:
            actual["si"] = actual["corrido"] = numero(f[c_si]) or 0.0      # cuenta sin movimientos: un solo renglón
            actual["total"] = (debe, haber, saldo)
        elif str(f[c_si]).strip() == "" and saldo is None and (debe or haber) and actual["movimientos"]:
            actual["total"] = (debe, haber, actual["corrido"])               # el total que cierra los movimientos
    if not cuentas:
        raise ValueError("No encontré renglones 'Cuenta : …' en el archivo: ¿es un auxiliar de Aspel COI?")
    for c in cuentas.values():
        c["si"] = c["si"] or 0.0
    return contpaqi.terminar(cuentas, info)


revisar = contpaqi.revisar
balanza_del_mes = contpaqi.balanza_del_mes


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    try:
        cuentas, info = leer(sys.argv[1])
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    print(f"{len(cuentas)} cuentas ({sum(1 for c in cuentas.values() if c['de_mayor'])} de mayor), "
          f"{sum(c['movimientos'] for c in cuentas.values()):,} movimientos, meses {info['meses'][0]} a {info['meses'][-1]}")
    for nombre, ok, detalle in revisar(cuentas, info):
        print(f"  {'OK  ' if ok else 'OJO '} {nombre}: {detalle}")


if __name__ == "__main__":
    main()
