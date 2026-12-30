"""Libro Mayor de CONTPAQi -> balanza de comprobación de un mes (FORMAT de la ruta Financiero).

El reporte trae, por cuenta, su saldo inicial del periodo, cada movimiento (fecha, tipo de póliza,
concepto, cargo, abono, saldo) y un total. Los saldos vienen en la naturaleza de la cuenta (un pasivo
se ve en positivo): la naturaleza se deduce de cómo corre el saldo con cada movimiento.

  python3 contpaqi.py datos/RentaFast_Libro_Mayor_Sept.csv                    # qué trae
  python3 financiero.py datos/RentaFast_Libro_Mayor_Sept.csv --mes 2026-09    # lo procesa
"""
import csv, re, sys
import balanza
from balanza import numero, plano

FECHA = re.compile(r"^(\d{2})/([A-Za-z]{3})/(\d{4})$")
CUENTA = re.compile(r"^\d{2,4}(-\d{2,4}){1,4}$")
MESES = {m: i + 1 for i, m in enumerate("ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC".split())}


def _filas(ruta):
    if isinstance(ruta, list):
        return ruta
    if str(ruta).lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        ws = openpyxl.load_workbook(ruta, data_only=True, read_only=True).worksheets[0]
        ws.reset_dimensions()
        return [["" if v is None else str(v) for v in f] for f in ws.iter_rows(values_only=True)]
    for cod in ("utf-8-sig", "latin-1"):
        try:
            with open(ruta, encoding=cod, newline="") as f:
                return list(csv.reader(f))
        except UnicodeDecodeError:
            continue
    raise ValueError(f"No pude leer {ruta}")


DE_CAPITAL = re.compile(r"CAPITAL|RESULTADO DE EJERCICIO|RESULTADOS DE EJERCICIO|RESULTADO DEL EJERCICIO|UTILIDAD|PERDIDA|RESERVA LEGAL|APORTACION")


def es_libro_mayor(filas):
    textos = [str(c).strip() for f in filas[:12] for c in f]
    return any(t.replace(" ", "").upper().startswith("CONTPAQ") for t in textos) and any(t.startswith("Libro Mayor del") for t in textos)


def es_auxiliar(filas):
    textos = [str(c).strip() for f in filas[:12] for c in f]
    return any(t.replace(" ", "").upper().startswith("CONTPAQ") for t in textos) and any(plano(t).startswith("MOVIMIENTOS, AUXILIARES") for t in textos)


def leer(ruta):
    """Devuelve (cuentas, info). cuentas[codigo] = {'nombre', 'si', 'naturaleza', 'mov': {mes: [cargos, abonos]},
    'movimientos': n, 'total': (cargos, abonos, saldo) o None}. 'si' viene en la naturaleza de la cuenta."""
    filas = [[str(c).strip() for c in f] for f in _filas(ruta)]
    vacias = 0                                   # según con qué se abra el Excel, el reporte trae columnas vacías al inicio
    while vacias < 5 and not any(f[vacias] for f in filas if vacias < len(f)):
        vacias += 1
    filas = [f[vacias:] + [""] * 8 for f in filas]
    info = {"empresa": "", "periodo": "", "total": None, "avisos": []}
    for f in filas[:12]:
        if f[0].replace(" ", "").upper().startswith("CONTPAQ"):
            info["empresa"] = f[3]
        if f[0].startswith("Libro Mayor del"):
            info["periodo"] = f[0].replace("Libro Mayor del ", "")
    cuentas, actual = {}, None
    for f in filas:
        if CUENTA.match(f[0]) and plano(f[6]).startswith("SALDO INICIAL"):
            actual = {"nombre": f[1], "si": numero(f[7]) or 0.0, "naturaleza": None, "mov": {}, "movimientos": 0, "total": None,
                      "corrido": numero(f[7]) or 0.0}
            cuentas[f[0]] = actual
            continue
        if CUENTA.match(f[0]) and f[1] and numero(f[2]) is not None and not any(f[3:8]):
            # Libro Mayor condensado: la cuenta trae su saldo inicial al lado y un renglón por periodo, sin pólizas
            actual = {"nombre": f[1], "si": numero(f[2]), "naturaleza": None, "mov": {}, "movimientos": 0, "total": None,
                      "corrido": numero(f[2]), "condensado": True}
            cuentas[f[0]] = actual
            info["condensado"] = True
            continue
        m = FECHA.match(f[0])
        if m and actual is not None:
            mes = f"{m.group(3)}-{MESES[m.group(2).upper()]:02d}"
            en = (2, 3, 4) if actual.get("condensado") else (5, 6, 7)
            cargo, abono, saldo = numero(f[en[0]]) or 0.0, numero(f[en[1]]) or 0.0, numero(f[en[2]])
            par = actual["mov"].setdefault(mes, [0.0, 0.0])
            par[0] += cargo; par[1] += abono
            actual["movimientos"] += 1
            if saldo is not None and abs(cargo - abono) >= 0.005:       # ¿el saldo sube con los cargos o con los abonos?
                deudora = abs(actual["corrido"] + cargo - abono - saldo) < 0.015
                acreedora = abs(actual["corrido"] - cargo + abono - saldo) < 0.015
                if deudora != acreedora and actual["naturaleza"] is None:
                    actual["naturaleza"] = "D" if deudora else "A"
            if saldo is not None:
                actual["corrido"] = saldo
            continue
        if plano(f[4]).replace(" ", "") == "TOTAL:":
            if "T O T A L" in plano(f[4]):               # el total de todo el reporte viene con las letras separadas
                info["total"] = (numero(f[5]) or 0.0, numero(f[6]) or 0.0)
            elif f[7] and actual is not None and actual["total"] is None:
                actual["total"] = (numero(f[5]) or 0.0, numero(f[6]) or 0.0, numero(f[7]) or 0.0)
            elif not f[7]:
                info["total"] = (numero(f[5]) or 0.0, numero(f[6]) or 0.0)
    if not cuentas:
        raise ValueError("No encontré cuentas con 'Saldo inicial :' en el archivo: ¿es un Libro Mayor de CONTPAQi?")
    # En "Movimientos, Auxiliares del Catálogo" cada cuenta de detalle cierra con su renglón "Total:", aunque no
    # se haya movido; las acumulativas no lo traen. Una acumulativa puede agrupar cuentas que no cuelgan de ella
    # por código (104-002-001 junta a 104-002-002 y 104-002-003): se quita para no contar dos veces su saldo.
    if any(plano(c).startswith("MOVIMIENTOS, AUXILIARES") for f in filas[:12] for c in f):
        info["auxiliar"] = True
        con_total = sum(1 for c in cuentas.values() if c["total"] is not None)
        if con_total >= 0.3 * len(cuentas):
            orden = list(cuentas)
            segs = {k: balanza.segmentos(k) for k in orden}
            quitar = []
            for i, k in enumerate(orden):
                c = cuentas[k]
                if c["total"] is not None or c["movimientos"]:
                    c["de_mayor"] = False                     # es de detalle aunque tenga otras cuentas debajo de su código
                    continue
                if abs(c["si"]) < 0.01 or any(o != k and segs[o][:len(segs[k])] == segs[k] for o in orden):
                    continue
                suma = 0.0                                    # ¿su saldo es el de las cuentas que le siguen?
                for n, o in enumerate(orden[i + 1:i + 400], 1):
                    if segs[o][0] != segs[k][0]:
                        break
                    suma += cuentas[o]["si"]
                    if n >= 2 and abs(suma - c["si"]) < 0.02:
                        quitar.append(k)
                        break
            for k in quitar:
                del cuentas[k]
            if quitar:
                info["avisos"].append(f"{len(quitar)} cuentas acumulativas que agrupan a las que les siguen no entran a la balanza, "
                                      f"para no contar dos veces su saldo ({', '.join(quitar[:6])}" + ("…)." if len(quitar) > 6 else ")."))
    return terminar(cuentas, info)


def terminar(cuentas, info):
    """Lo que sigue a leer el reporte, igual para cualquier libro de movimientos por cuenta: qué cuentas son de
    mayor y la naturaleza de cada una."""
    # cuentas de mayor: las que tienen subcuentas. Su saldo es la suma de ellas; no traen movimientos propios.
    por_primero, segs = {}, {cod: balanza.segmentos(cod) for cod in cuentas}
    for cod in cuentas:
        por_primero.setdefault(segs[cod][0], []).append(cod)
    for cod, c in cuentas.items():           # es de mayor (a cualquier nivel) la que tiene otras cuentas debajo
        seg = segs[cod]
        if "de_mayor" not in c:              # el auxiliar ya lo dijo: detalle es la que trae su renglón de Total
            c["de_mayor"] = any(k != cod and segs[k][:len(seg)] == seg for k in por_primero[seg[0]])
        if c["de_mayor"] and c["movimientos"]:
            info["avisos"].append(f"{cod} {c['nombre']} es cuenta de mayor y trae movimientos propios: revisar.")
    # Sin movimiento que la delate: la naturaleza de sus cuentas hermanas (misma cuenta de mayor) que sí se
    # movieron; si no hay, la del tipo de cuenta. (El voto por primer dígito se probó y falla: una sola cuenta
    # de pérdida con movimiento volteaba todo el capital.)
    import collections
    por_mayor, por_digito = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    for cod, c in cuentas.items():
        if c["naturaleza"] and not c["de_mayor"]:
            por_mayor[segs[cod][0]][c["naturaleza"]] += 1
            por_digito[cod[0]][c["naturaleza"]] += 1
    # Antes que el voto del grupo, lo que el nombre dice sin duda: la depreciación acumulada es acreedora aunque todo su
    # grupo sea deudor, y una pérdida guardada en el capital es deudora aunque todo el capital sea acreedor.
    for cod, c in cuentas.items():
        if c["naturaleza"] is None and not c["de_mayor"]:
            n = plano(c["nombre"])
            if cod[0] == "1" and balanza.CONTRA_ACTIVO.search(n):
                c["naturaleza"], c["supuesta"] = "A", True
            elif cod[0] == "3" and re.match(r"^PERDIDAS?\b", n) and "UTILIDAD" not in n:
                c["naturaleza"], c["supuesta"] = "D", True
    # en el código agrupador del SAT, estas cuentas van al revés que el resto de su grupo
    SAT_AL_REVES = {"402": "D", "502": "A", "503": "A", "504": "A", "702": "A", "704": "A"}
    for cod, c in cuentas.items():
        if c["naturaleza"] is None:
            votos = por_mayor[segs[cod][0]]
            if votos and votos.most_common(1)[0][1] >= 0.75 * sum(votos.values()):
                c["naturaleza"], c["supuesta"] = votos.most_common(1)[0][0], True
            elif len(segs[cod][0]) == 3 and segs[cod][0] in SAT_AL_REVES:
                c["naturaleza"] = SAT_AL_REVES[segs[cod][0]]

    for cod, c in cuentas.items():
        if c["naturaleza"] is None:
            c["supuesta"] = True
            mayor = next((cuentas[k] for k in por_primero[segs[cod][0]] if len(segs[k]) == 1), c)
            d = cod[0]
            if d == "1":
                c["naturaleza"] = "A" if balanza.CONTRA_ACTIVO.search(plano(mayor["nombre"]) + " " + plano(c["nombre"])) else "D"
            elif d == "0" and DE_CAPITAL.search(plano(mayor["nombre"]) + " " + plano(c["nombre"])):
                c["naturaleza"] = "A"            # catálogos que guardan el capital en 000-03xx: el dígito no dice nada
            else:
                c["naturaleza"] = "A" if d in "234" else "D"
    # Una subcuenta sin movimiento puede ir al revés que su cuenta de mayor (la pérdida de un año dentro de
    # Resultado de ejercicios anteriores). Se descubre porque, con ella volteada, las subcuentas suman lo que dice la mayor.
    import itertools
    for cod, p in sorted(cuentas.items(), key=lambda kv: -len(segs[kv[0]])):      # primero las de más abajo
        if not p["de_mayor"]:
            continue
        seg = segs[cod]
        suyas = [cuentas[k] for k in por_primero[seg[0]] if not cuentas[k]["de_mayor"] and segs[k][:len(seg)] == seg]
        firmado = lambda c: c["si"] if c["naturaleza"] == "D" else -c["si"]
        sobra = abs(sum(firmado(c) for c in suyas)) - abs(p["si"])
        if abs(sobra) <= 1:
            continue
        dudosas = [c for c in suyas if not c["movimientos"] and abs(c["si"]) >= 0.01][:60]
        for n in (1, 2):
            hallada = next((g for g in itertools.combinations(dudosas, n)
                            if abs(abs(sum(firmado(c) for c in suyas) - 2 * sum(firmado(c) for c in g)) - abs(p["si"])) <= 1), None)
            if hallada:
                for c in hallada:
                    c["naturaleza"] = "A" if c["naturaleza"] == "D" else "D"
                break
    # Lo mismo a nivel de todo el reporte: una cuenta sin movimiento y sin subcuentas puede ir al revés que su grupo (una
    # cuenta deudora entre los ingresos: cancelaciones, refacciones). Los saldos iniciales tienen que sumar cero: si no
    # suman y voltear una, dos o tres de las que se supusieron lo arregla de una sola manera, son esas.
    firmado = lambda c: c["si"] if c["naturaleza"] == "D" else -c["si"]
    detalle = [c for c in cuentas.values() if not c["de_mayor"]]
    sobra = sum(firmado(c) for c in detalle)
    if abs(sobra) > 1 and info.get("auxiliar"):
        # solo cuentas de resultados: en el balance la naturaleza la da el grupo, y entre cientos de clientes y proveedores
        # sin movimiento siempre habría alguna combinación que cierre por casualidad
        dudosas = sorted((c for k, c in cuentas.items() if not c["de_mayor"] and k[0] in "456789" and c.get("supuesta") and not c["movimientos"]
                          and abs(c["si"]) >= 1), key=lambda c: -abs(c["si"]))[:40]
        for n in (1, 2, 3):
            halladas = [g for g in itertools.combinations(dudosas, n) if abs(sobra - 2 * sum(firmado(c) for c in g)) <= 1]
            if len(halladas) == 1:
                for c in halladas[0]:
                    c["naturaleza"] = "A" if c["naturaleza"] == "D" else "D"
                info["avisos"].append("Por los saldos iniciales, " + ", ".join(k for k, c in cuentas.items() if any(c is x for x in halladas[0]))
                                      + " va al revés que su grupo (" + ", ".join("deudora" if c["naturaleza"] == "D" else "acreedora" for c in halladas[0]) + ").")
            if halladas:
                break
    info["meses"] = sorted({m for c in cuentas.values() for m in c["mov"]})
    return cuentas, info


def revisar(cuentas, info):
    """Revisiones del propio reporte. Lista de (nombre, ok, detalle)."""
    r = []
    car = sum(v[0] for c in cuentas.values() for v in c["mov"].values())
    abo = sum(v[1] for c in cuentas.values() for v in c["mov"].values())
    r.append(("Cargos = Abonos en todo el periodo", abs(car - abo) < 0.05, f"{car:,.2f} / {abo:,.2f}"))
    if info["total"]:
        r.append(("Los movimientos leídos suman el total del reporte", abs(car - info["total"][0]) < 0.05 and abs(abo - info["total"][1]) < 0.05,
                  f"leído {car:,.2f} / reporte {info['total'][0]:,.2f}"))
    malas = []
    for cod, c in cuentas.items():
        if c["total"] and not c["de_mayor"]:
            d, h = sum(v[0] for v in c["mov"].values()), sum(v[1] for v in c["mov"].values())
            final = c["si"] + (d - h if c["naturaleza"] == "D" else h - d)
            if abs(d - c["total"][0]) > 0.02 or abs(h - c["total"][1]) > 0.02 or abs(final - c["total"][2]) > 0.02:
                malas.append(cod)
    r.append(("Cada cuenta: saldo inicial ± movimientos = saldo final del reporte", not malas,
              f"{sum(1 for c in cuentas.values() if not c['de_mayor'])} cuentas" if not malas else "no coinciden: " + ", ".join(malas[:8])))
    inicial = sum(c["si"] * (1 if c["naturaleza"] == "D" else -1) for c in cuentas.values() if not c["de_mayor"])
    detalle = f"diferencia {inicial:,.2f}"
    if abs(inicial) >= 0.05:
        # el Libro Mayor se puede imprimir solo con las cuentas que se movieron: el capital casi nunca se mueve y no sale
        de_capital = [c for k, c in cuentas.items() if not c["de_mayor"] and (k[0] == "3" or (k[0] == "0" and DE_CAPITAL.search(plano(c["nombre"]))))]
        if not de_capital:
            detalle += ("; el reporte no trae ninguna cuenta de capital: se imprimió solo con las cuentas que tuvieron movimiento. "
                        "Pedir el libro con todas las cuentas o la balanza del mismo periodo")
    r.append(("Los saldos iniciales cuadran", abs(inicial) < 0.05, detalle))
    return r


def balanza_del_mes(cuentas, mes):
    """Filas de balanza (código, nombre, saldo inicial, cargos, abonos, saldo final), saldos con signo deudor."""
    seg_de = {cod: balanza.segmentos(cod) for cod in cuentas}
    debajo_de = {}                                  # prefijo -> cuántas cuentas de detalle caen debajo (incluida ella)
    for cod, c in cuentas.items():
        if not c["de_mayor"]:
            s = seg_de[cod]
            for n in range(1, len(s) + 1):
                debajo_de[s[:n]] = debajo_de.get(s[:n], 0) + 1
    hojas, intermedias = {}, {}
    for cod, c in cuentas.items():
        if c["de_mayor"]:
            continue
        signo = 1 if c["naturaleza"] == "D" else -1
        si = signo * c["si"] + sum(d - h for m, (d, h) in c["mov"].items() if m < mes)
        d, h = c["mov"].get(mes, (0.0, 0.0))
        debajo = debajo_de[seg_de[cod]] > 1          # una cuenta de detalle con otras debajo: va como subcuenta propia
        hojas[cod + "-PROPIA" if debajo else cod] = [cod + "-PROPIA" if debajo else cod, c["nombre"], si, d, h, si + d - h]
        if debajo:
            intermedias[cod] = c["nombre"]
    sumas = {}                                       # prefijo -> suma de las hojas que caen debajo
    for k, f in hojas.items():
        s = balanza.segmentos(k)
        for n in range(1, len(s) + 1):
            t = sumas.setdefault(s[:n], [0.0, 0.0, 0.0, 0.0])
            for i in range(4):
                t[i] += f[2 + i]
    filas = dict(hojas)
    for cod, c in cuentas.items():
        if c["de_mayor"]:
            filas[cod] = [cod, c["nombre"]] + list(sumas.get(seg_de[cod], [0.0, 0.0, 0.0, 0.0]))
    for cod, nombre in intermedias.items():
        filas[cod] = [cod, nombre] + list(sumas.get(seg_de[cod], [0.0, 0.0, 0.0, 0.0]))
    return [[f[0], f[1]] + [round(v, 2) for v in f[2:]] for _, f in sorted(filas.items())]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    try:
        cuentas, info = leer(sys.argv[1])
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    print(f"{info['empresa']}. Libro Mayor del {info['periodo']}")
    print(f"{len(cuentas)} cuentas ({sum(1 for c in cuentas.values() if c['de_mayor'])} de mayor), "
          f"{sum(c['movimientos'] for c in cuentas.values()):,} movimientos, meses {info['meses'][0]} a {info['meses'][-1]}")
    for nombre, ok, detalle in revisar(cuentas, info):
        print(f"  {'OK  ' if ok else 'OJO '} {nombre}: {detalle}")
    for a in info["avisos"]:
        print(f"  OJO  {a}")


if __name__ == "__main__":
    main()
