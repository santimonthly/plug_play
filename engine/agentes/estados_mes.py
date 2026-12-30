"""
Estados financieros por mes que imprime el sistema del cliente, cuando no manda balanza.

Formato (CONTPAQi, "Balance general" y "Estado de resultados" comparativos): un renglón por cuenta con el nombre
en la primera columna y un mes por columna. La sangría del nombre da la estructura:

    ACTIVO                         título de sección, sin importes
      BANCOS                       grupo (hace de cuenta de mayor)
        BANORTE        334,556.59  cuenta
      Total BANCOS     946,846.94  total del grupo: sirve para comprobar, no se suma
    SUMA DEL ACTIVO

No trae códigos de cuenta: se arman con la sección y el orden (101-001 = primer grupo del activo, primera cuenta),
para que el resto del agente trabaje igual que con una balanza de varios meses.

    leer_hoja(filas, nombre)  -> un estado, o None si la hoja no es uno de estos
    juntar(ruta)              -> (cuentas, meses, notas) con balance y resultados del mismo cliente
    revisar(cuentas, meses)   -> [(mes, diferencia)] de Activo - Pasivo - Capital - resultado acumulado del año
"""
import os
import re

from balanza import numero, plano

MESES = {"ENERO": 1, "FEBRERO": 2, "MARZO": 3, "ABRIL": 4, "MAYO": 5, "JUNIO": 6, "JULIO": 7, "AGOSTO": 8,
         "SEPTIEMBRE": 9, "OCTUBRE": 10, "NOVIEMBRE": 11, "DICIEMBRE": 12}
CORTAS = {"ENE": 1, "FEB": 2, "MZO": 3, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AGO": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DIC": 12}
EN_INGLES = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
# sección -> (primer dígito del código, signo con que entra). "E" son los egresos de CONTPAQi: costo, gasto u otros según el grupo
SECCIONES = {"ACTIVO": ("1", 1), "ASSETS": ("1", 1), "ASSET": ("1", 1),
             "PASIVO": ("2", 1), "LIABILITIES": ("2", 1), "LIABILITY": ("2", 1),
             "CAPITAL": ("3", 1), "EQUITY": ("3", 1), "OWNERS EQUITY": ("3", 1), "STOCKHOLDERS EQUITY": ("3", 1),
             "INGRESOS": ("4", 1), "INCOME": ("4", 1), "REVENUE": ("4", 1), "REVENUES": ("4", 1),
             "COST OF GOODS SOLD": ("5", -1), "COST OF SALES": ("5", -1), "COSTOS": ("5", -1),
             "EGRESOS": ("E", -1), "EXPENSES": ("6", -1), "OPERATING EXPENSES": ("6", -1), "GASTOS": ("6", -1),
             "OTHER INCOME": ("7", 1), "OTHER EXPENSES": ("7", -1), "OTHER EXPENSE": ("7", -1)}
CONTENEDORES = {"LIABILITIES AND EQUITY", "LIABILITIES & EQUITY", "PASIVO Y CAPITAL"}     # títulos que solo envuelven a otros
DEL_EJERCICIO = re.compile(r"^(UTILIDAD O \(PERDIDA\)( DEL EJERCICIO)?|NET INCOME|CURRENT YEAR INCOME/LOSS.*|NET OPERATING INCOME|NET OTHER INCOME|GROSS PROFIT)$")
DE_COSTO = re.compile(r"^(COSTO|COMPRAS|DEV\.? ?Y REB)")        # el sistema recorta: "DEV.Y REB. SOBRE" (compras)
DE_OTROS = re.compile(r"FINANCIER|IMPUESTOS ANUALES|\bISR\b|I\.S\.R|\bPTU\b|P\.T\.U|DEPRECIACI|AMORTIZACI")


def _mes_de(celda):
    """(año o None, mes) si la celda rotula un mes: 'Enero', 'Jan 2023', una fecha."""
    if hasattr(celda, "year") and hasattr(celda, "month"):
        return celda.year, celda.month
    t = plano(celda).strip()
    if t in MESES:
        return None, MESES[t]
    m = re.match(r"^([A-Z]{3})[A-Z]*\.? (20\d{2})$", t)
    if m and m.group(1) in EN_INGLES:
        return int(m.group(2)), EN_INGLES[m.group(1)]
    m = re.match(r"^(20\d{2})-(\d{2})-\d{2}", t)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def _encabezado(filas):
    """(renglón, {(año, mes): columna}) de la fila que rotula los meses."""
    for i, f in enumerate(filas[:12]):
        cols = {}
        for j, c in enumerate(f):
            m = _mes_de(c)
            if m and m not in cols:
                cols[m] = j
        if len(cols) >= 3:
            return i, cols
    return None, None


def _renglones(datos, c_nom, cols):
    """(renglones, totales) de un estado: cols = {llave: columna}. El grupo de cada cuenta es el título abierto más cercano."""
    seccion, n_grupo, pila, renglones, totales = None, 0, [], [], {}
    for f in datos:
        crudo = str(f[c_nom]) if len(f) > c_nom and f[c_nom] is not None else ""
        nombre_r = crudo.strip()
        if not nombre_r:
            continue
        sangria = len(crudo) - len(crudo.lstrip(" "))
        v = {m: numero(f[j]) if j < len(f) and str(f[j] if f[j] is not None else "").strip() else None for m, j in cols.items()}
        tiene = any(x is not None for x in v.values())
        v = {m: (x or 0.0) for m, x in v.items()}
        t = re.sub(r"[':.]", "", plano(nombre_r)).strip()
        # se acabó el grupo abierto; hay sistemas que ponen la cuenta con la misma sangría que su título
        while pila and (pila[-1][0] > sangria or (pila[-1][0] == sangria and (not tiene or t.startswith(("TOTAL", "SUMA"))))):
            pila.pop()
        if t.startswith(("TOTAL ", "SUMA ")) or t in ("TOTAL", "SUMA"):
            totales[t] = v
            continue
        if DEL_EJERCICIO.match(t):                    # la suma del estado de resultados: no es una cuenta
            totales["UTILIDAD"] = v
            continue
        if t.startswith("UTILIDAD O (PERDIDA) ANTERIOR"):     # capital: lo ganado en años anteriores, sin repartir
            n_grupo += 1
            renglones.append({"seccion": "CAPITAL", "grupo": "RESULTADO DE EJERCICIOS ANTERIORES", "n_grupo": n_grupo, "nombre": nombre_r, "v": v})
            continue
        if not tiene:
            if t in SECCIONES:
                seccion, pila = t, []
            elif t in CONTENEDORES:
                pila = []
            elif seccion is not None and sangria > 0:
                n_grupo += 1
                pila.append((sangria, nombre_r, n_grupo))
            continue                                  # sin sangría y fuera de la lista: una nota suelta del cliente
        if seccion is None or sangria == 0:
            continue                                  # un total sin la palabra Total (Gross Profit, Utilidad bruta)
        if not pila:                                  # cuenta suelta, sin grupo: ella misma hace de grupo
            n_grupo += 1
            renglones.append({"seccion": seccion, "grupo": nombre_r, "n_grupo": n_grupo, "nombre": nombre_r, "v": v})
        else:
            renglones.append({"seccion": seccion, "grupo": pila[-1][1], "n_grupo": pila[-1][2], "nombre": nombre_r, "v": v})
    return renglones, totales


def leer_hoja(filas, nombre=""):
    """{'tipo': 'balance' | 'resultados', 'anio', 'meses': [1..n], 'renglones': [...], 'totales': {...}} o None.
    Cada renglón: {'seccion', 'grupo', 'n_grupo', 'nombre', 'v': {mes: importe}}, con los importes como vienen impresos.
    Sirve para los comparativos de CONTPAQi y para el Balance Sheet y el Profit and Loss por mes de QuickBooks."""
    i_enc, cols = _encabezado(filas)
    if i_enc is None:
        return None
    arriba = " ".join(plano(c) for f in filas[:i_enc + 1] for c in f if isinstance(c, str) and c.strip()) + " ¦ " + plano(nombre)
    anios = {a for a, _ in cols if a}
    if anios:
        anio = max(anios)                             # el encabezado ya dice el año: 'Jan 2023'
        cols = {m: j for (a, m), j in cols.items() if a == anio}
    else:
        titulo = re.search(r"(?:BALANCE GENERAL|ESTADO DE RESULTADOS|POSICION FINANCIERA)[^¦]*?(20\d{2})", arriba)
        anio = int(titulo.group(1)) if titulo else next((int(a) for a in re.findall(r"(20\d{2})", arriba)), None)
        cols = {m: j for (_, m), j in cols.items()}
    if anio is None:
        return None
    datos = filas[i_enc + 1:]
    primera = min(cols.values())
    # el nombre va en la primera columna con texto; QuickBooks a veces pone antes el número de cuenta
    c_nom = max(range(min(primera, 3)), key=lambda j: sum(1 for f in datos if j < len(f) and isinstance(f[j], str) and f[j].strip() and numero(f[j]) is None), default=0)
    # la hoja "aplanada" que arma el analista (grupo en una columna, cuenta en la siguiente) no trae las secciones
    if primera >= 2:
        texto = lambda x: isinstance(x, str) and x.strip() and numero(x) is None
        con_dos = sum(1 for f in datos if len(f) > 1 and texto(f[0]) and texto(f[1]))
        if con_dos > 0.5 * max(1, sum(1 for f in datos if len(f) > 1 and (texto(f[0]) or texto(f[1])))):
            return None
    renglones, totales = _renglones(datos, c_nom, cols)
    if len(renglones) < 5 or len({r["seccion"] for r in renglones}) < 2:
        return None                                   # un estado trae al menos dos secciones (activo y pasivo, ingresos y egresos)
    de_balance = sum(1 for r in renglones if SECCIONES[r["seccion"]][0] in "123")
    tipo = "balance" if de_balance > len(renglones) / 2 else "resultados"
    # hasta qué mes llega: lo dice el nombre de la hoja ("DE ENERO A JUNIO"); el sistema repite el último saldo en los
    # meses que faltan. Si no lo dice, se quitan los meses del final que no cambian nada o vienen en ceros.
    meses = sorted(cols)
    corte = re.search(r"\bA\s+([A-Z]{3,10})", plano(nombre))
    hasta = (MESES.get(corte.group(1)) or CORTAS.get(corte.group(1)[:3])) if corte else None
    if hasta:
        meses = [m for m in meses if m <= hasta]
    else:
        while len(meses) > 1 and all(abs(r["v"][meses[-1]] - (r["v"][meses[-2]] if tipo == "balance" else 0.0)) < 0.005 for r in renglones):
            meses.pop()
    return {"tipo": tipo, "anio": anio, "meses": meses, "renglones": renglones, "totales": totales}


# ---- Estados de UN solo mes (sistemas de hotel): el balance trae saldo inicial, cambio neto y saldo final; el estado
# ---- de operación trae "Current Period" y "Year-To-Date", con una hoja por departamento y una de resumen.
# Se leen como dos meses: el anterior (saldo inicial; resultado acumulado hasta antes del mes) y el del reporte.
SECCION_OPERACION = (("REVENUE", "INCOME"), ("DEPARTMENTAL EXPENSES", "COST OF GOODS SOLD"), ("UNDISTRIBUTED EXPENSES", "EXPENSES"),
                     ("NON-OPERATING", "OTHER EXPENSES"), ("INTEREST, DEPRECIATION", "OTHER EXPENSES"), ("FIXED", "OTHER EXPENSES"))


def _mes_del_nombre(texto):
    """(año o None, mes o None) que dice el nombre de un archivo: 'ENE - BALANCE SHEET VER.01-24-0531', 'Junio 2024'."""
    t = plano(texto)
    anio = next((int(a) for a in re.findall(r"(?<!\d)(20\d{2})(?!\d)", t)), None)
    mes = None
    for palabra in re.findall(r"[A-Z]{3,10}", t):
        mes = MESES.get(palabra) or CORTAS.get(palabra) or (EN_INGLES.get(palabra[:3]) if len(palabra) == 3 else None)
        if mes:
            break
    corto = re.search(r"(?<!\d)(0[1-9]|1[0-2])-(\d{2})-", t)           # mes-año del periodo: 01-24
    if corto:
        mes, anio = mes or int(corto.group(1)), anio or 2000 + int(corto.group(2))
    return anio, mes


def _balance_un_mes(filas):
    """(renglones, totales) con v = {'antes': saldo inicial, 'mes': saldo final}, o None si la hoja no es ese balance."""
    for i, f in enumerate(filas[:10]):
        t = [plano(c).strip() for c in f]
        if "BEGINNING BALANCE" in t and "ENDING BALANCE" in t:
            renglones, totales = _renglones(filas[i + 1:], 0, {"antes": t.index("BEGINNING BALANCE"), "mes": t.index("ENDING BALANCE")})
            return (renglones, totales) if len(renglones) >= 5 else None
    return None


def _operacion_un_mes(hojas):
    """(renglones, utilidad, anio) del estado de operación: una hoja de resumen y una por departamento.
    v = {'antes': acumulado del año sin este mes, 'mes': el mes}. Solo entran los departamentos que el resumen lista: el
    reporte repite la nómina de todos en una hoja aparte."""
    def columnas(filas):
        for f in filas[:4]:
            t = [plano(c).strip() for c in f]
            if "CURRENT PERIOD" in t and "YEAR-TO-DATE" in t:
                return t.index("CURRENT PERIOD"), t.index("YEAR-TO-DATE")
        return None
    con = [(n, f, columnas(f)) for n, f in hojas]
    con = [(n, f, c) for n, f, c in con if c]
    if len(con) < 2:
        return None
    resumen = next(((n, f, c) for n, f, c in con if plano(n).strip() in ("SUMMARY", "RESUMEN")), con[0])
    anio = next((int(a) + 1 for f in resumen[1][:4] for c in f for a in re.findall(r"PRIOR \((20\d{2})\)", plano(c))), None)
    # el resumen dice en qué sección cae cada departamento y cuánto da la utilidad
    seccion_de, seccion, utilidad = {}, None, None
    for f in resumen[1]:
        t = plano(f[0]).strip() if f else ""
        tiene = len(f) > resumen[2][0] and str(f[resumen[2][0]] if f[resumen[2][0]] is not None else "").strip() != ""
        if not t:
            continue
        if t.startswith("TOTAL "):
            continue
        if not tiene:
            seccion = next((s for clave, s in SECCION_OPERACION if clave in t), None) if "PROFIT" not in t else None
        elif seccion:
            seccion_de.setdefault((t, seccion == "INCOME"), seccion)
        if tiene and t in ("NET OPERATING INCOME", "NET INCOME", "NET INCOME (LOSS)", "INCOME BEFORE TAXES"):
            utilidad = {"mes": numero(f[resumen[2][0]]) or 0.0, "acum": numero(f[resumen[2][1]]) or 0.0}
    renglones, n_grupo, grupos = [], 0, {}
    for nombre, filas, (c_mes, c_acum) in con:
        if nombre == resumen[0]:
            continue
        depto = plano(nombre).strip()
        pendientes = []
        for f in filas:
            t = plano(f[0]).strip() if f else ""
            coa = str(f[1]).strip() if len(f) > 1 and f[1] is not None else ""
            if t.startswith("TOTAL "):
                es_ingreso = bool(re.search(r"REVENUE|INCOME", t)) and "EXPENSE" not in t
                seccion = seccion_de.get((depto, es_ingreso)) or next((s for (d, _), s in seccion_de.items() if d == depto), None)
                if seccion and pendientes:            # un grupo por departamento: sus ingresos por un lado y sus gastos por otro
                    if (depto, es_ingreso) not in grupos:
                        n_grupo += 1
                        grupos[(depto, es_ingreso)] = n_grupo
                    for nom, mes, acum in pendientes:
                        renglones.append({"seccion": seccion, "grupo": nombre.strip() + (" (revenue)" if es_ingreso else ""),
                                          "n_grupo": grupos[(depto, es_ingreso)], "nombre": nom, "v": {"antes": acum - mes, "mes": mes}})
                pendientes = []
            elif t and coa and len(f) > c_acum and str(f[c_mes] if f[c_mes] is not None else "").strip() != "":
                pendientes.append((str(f[0]).strip(), numero(f[c_mes]) or 0.0, numero(f[c_acum]) or 0.0))
        seccion = next((s for (d, _), s in seccion_de.items() if d == depto), None)
        if seccion and pendientes:                    # departamento de un renglón, sin Total
            n_grupo += 1
            renglones += [{"seccion": seccion, "grupo": nombre.strip(), "n_grupo": n_grupo, "nombre": nom, "v": {"antes": acum - mes, "mes": mes}}
                          for nom, mes, acum in pendientes]
    return (renglones, utilidad, anio) if len(renglones) >= 5 else None


def es_de_un_mes(filas):
    """La hoja es un balance con saldo inicial y final, o un estado de operación con el mes y el acumulado."""
    for f in filas[:10]:
        t = {plano(c).strip() for c in f}
        if {"BEGINNING BALANCE", "ENDING BALANCE"} <= t or {"CURRENT PERIOD", "YEAR-TO-DATE"} <= t:
            return True
    return False


def _un_mes(ruta, hojas):
    """Los estados de un solo mes que trae el archivo, con la misma forma que leer_hoja. El mes 0 es diciembre del año anterior."""
    anio, mes = _mes_del_nombre(os.path.basename(ruta))
    salida = []
    op = _operacion_un_mes(hojas)
    if op and mes:
        renglones, utilidad, anio_op = op
        e = {"tipo": "resultados", "anio": anio_op or anio, "meses": [mes - 1, mes], "totales": {"UTILIDAD": utilidad} if utilidad else {},
             "renglones": [{**r, "v": {mes - 1: r["v"]["antes"], mes: r["v"]["mes"]}} for r in renglones], "un_mes": True, "acumulado_antes": True,
             "hoja": "todas", "archivo": os.path.basename(ruta)}
        if e["anio"]:
            salida.append(e)
    for nombre, filas in hojas:
        b = _balance_un_mes(filas)
        if b and mes:
            salida.append({"tipo": "balance", "anio": anio, "meses": [mes - 1, mes], "totales": b[1], "un_mes": True, "hoja": nombre,
                           "archivo": os.path.basename(ruta), "renglones": [{**r, "v": {mes - 1: r["v"]["antes"], mes: r["v"]["mes"]}} for r in b[0]]})
    return salida


def _clave(anio, m):
    return f"{anio}-{m:02d}" if m else f"{anio - 1}-12"


def _de_un_archivo(ruta):
    """Todos los estados por mes que trae un archivo, una entrada por hoja."""
    import censo
    salida = []
    hojas = censo.libro(ruta)
    for nombre, filas in hojas:
        e = leer_hoja(filas, nombre)
        if e:
            salida.append({**e, "hoja": nombre, "archivo": os.path.basename(ruta)})
    return salida or _un_mes(ruta, hojas)


def juntar(ruta):
    """(cuentas, meses, notas) con el balance y los resultados. Si el archivo trae solo uno de los dos estados, el otro se
    busca en los demás Excel de la misma carpeta. cuentas[codigo] = {'nombre', 'v': {'AAAA-MM': importe}}: el balance con
    activo, pasivo y capital en positivo; los resultados con el ingreso en positivo y costos y gastos en negativo.
    Se emparejan las hojas impresas al mismo mes de corte: el sistema deja corregir meses ya cerrados, y un balance de
    junio no cuadra contra un estado de resultados impreso en agosto."""
    todos = _de_un_archivo(ruta)
    if not todos:
        raise ValueError("No encontré un Balance general ni un Estado de resultados por mes en el archivo.")
    notas = []
    if len({e["tipo"] for e in todos}) < 2:
        carpeta = os.path.dirname(os.path.abspath(ruta))
        for otro in sorted(os.listdir(carpeta)):
            if otro.startswith(("~", ".")) or not otro.lower().endswith((".xlsx", ".xlsm", ".xls")) or otro == os.path.basename(ruta):
                continue
            try:
                todos += [e for e in _de_un_archivo(os.path.join(carpeta, otro)) if e["tipo"] not in {x["tipo"] for x in todos if x["archivo"] == os.path.basename(ruta)}]
            except Exception:
                continue
    for e in todos:                                   # el balance de un mes no siempre dice el año: lo dice su estado de operación
        if e["anio"] is None:
            e["anio"] = next((o["anio"] for o in todos if o["anio"] and o.get("un_mes") and o["meses"] == e["meses"]), None)
    todos = [e for e in todos if e["anio"]]
    if not todos:
        raise ValueError("No pude saber de qué año son los estados.")
    anio = max(e["anio"] for e in todos)
    de = {t: [e for e in todos if e["tipo"] == t and e["anio"] == anio] for t in ("balance", "resultados")}
    estados, falta = {}, set()
    if de["balance"] and de["resultados"]:
        b, r = max(((b, r) for b in de["balance"] for r in de["resultados"]),
                   key=lambda p: (p[0]["meses"][-1] == p[1]["meses"][-1], min(p[0]["meses"][-1], p[1]["meses"][-1])))
        estados = {"balance": b, "resultados": r}
    else:
        t = "balance" if de["balance"] else "resultados"
        estados = {t: max(de[t], key=lambda e: e["meses"][-1])}
        falta = {"balance", "resultados"} - {t}
    for tipo, e in estados.items():
        notas.append(f"{'Balance general' if tipo == 'balance' else 'Estado de resultados'}: {e['archivo']}, hoja {e['hoja'].strip()}, "
                     f"{len(e['renglones'])} cuentas, {e['anio']}, " + (f"solo el mes {e['meses'][-1]}." if e.get("un_mes") else f"meses {e['meses'][0]} a {e['meses'][-1]}."))
    if falta:
        notas.append("OJO falta el " + ("Estado de resultados" if "resultados" in falta else "Balance general")
                     + ": con uno solo no se puede comprobar que el balance cuadre.")
    comunes = sorted(set.intersection(*(set(e["meses"]) for e in estados.values())))
    if not comunes:
        raise ValueError("El balance y el estado de resultados no tienen meses en común.")
    anio = next(iter(estados.values()))["anio"]
    cuentas, grupos = {}, {}
    for tipo in ("balance", "resultados"):
        for r in estados.get(tipo, {"renglones": []})["renglones"]:
            digito, signo = SECCIONES[r["seccion"]]
            if digito == "E":                         # egresos de CONTPAQi: el grupo dice si es costo, gasto u otros
                g = plano(r["grupo"])
                digito = "5" if DE_COSTO.match(g) else "7" if DE_OTROS.search(g) else "6"
            llave = (tipo, r["n_grupo"])              # el sistema recorta los nombres: tres grupos se llaman "GASTOS DE"
            if llave not in grupos:
                grupos[llave] = [f"{digito}{sum(1 for g_ in grupos.values() if g_[0][0] == digito) + 1:02d}", 0]
                cuentas[grupos[llave][0]] = {"nombre": r["grupo"].strip(), "v": {_clave(anio, m): 0.0 for m in comunes}}
            mayor = grupos[llave]
            mayor[1] += 1
            v = {_clave(anio, m): signo * r["v"][m] for m in comunes}
            cuentas[f"{mayor[0]}-{mayor[1]:03d}"] = {"nombre": r["nombre"], "v": v}
            for m, x in v.items():
                cuentas[mayor[0]]["v"][m] += x
    meses = [_clave(anio, m) for m in comunes]
    malos = [(m, d) for m, d in revisar(cuentas, meses) if abs(d) >= 1]
    if malos and not falta:
        notas.append("OJO el balance no cuadra contra el resultado acumulado en " + ", ".join(f"{m} ({d:,.2f})" for m, d in malos[:6]))
    return cuentas, meses, notas


def revisar(cuentas, meses):
    """[(mes, Activo - Pasivo - Capital - resultado acumulado del año)] con las cuentas de último nivel."""
    hojas = [k for k in cuentas if "-" in k]
    salida, acumulado = [], 0.0
    for i, mes in enumerate(meses):
        if i and mes[:4] != meses[i - 1][:4]:
            acumulado = 0.0
        suma = {d: sum(cuentas[k]["v"][mes] for k in hojas if k[0] == d) for d in "1234567"}
        acumulado += suma["4"] + suma["5"] + suma["6"] + suma["7"]
        salida.append((mes, round(suma["1"] - suma["2"] - suma["3"] - acumulado, 2)))
    return salida
