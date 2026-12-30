import collections
"""Lector de balanzas de comprobación (FORMAT de la ruta Financiero).

Lee la balanza como llega (xlsx o csv), sin IA: ubica las columnas, arma el
árbol de cuentas, deduce la naturaleza de cada cuenta y revisa que cuadre.
Sirve para códigos tipo 1120-001-000 y tipo 401.01.01.
"""
import csv, re, unicodedata

CODIGO = re.compile(r"^\d[\d.\- ]*\d$|^\d$|^\d{3,}([.\-][A-Za-z0-9]{1,8})+$")   # la subcuenta puede traer letras (114101-C333)
ENCABEZADOS = {
    "codigo": ("CUENTA", "CODIGO", "NUMERO", "NO."),
    "nombre": ("NOMBRE", "DESCRIPCION", "CONCEPTO"),
    "si": ("SALDO INICIAL", "INICIAL", "SALDO ANTERIOR"),
    "cargos": ("CARGO", "DEBE", "DEBITO"),
    "abonos": ("ABONO", "HABER", "CREDITO"),
    "sf": ("SALDO FINAL", "FINAL", "SALDO ACTUAL"),
}
# Código agrupador del SAT, primer nivel: nombre de las cuentas de mayor cuando la balanza trae solo subcuentas
SAT = {
    "101": "Caja", "102": "Bancos", "103": "Inversiones", "104": "Otros instrumentos financieros", "105": "Clientes",
    "106": "Cuentas y documentos por cobrar", "107": "Deudores diversos", "108": "Estimación de cuentas incobrables",
    "109": "Pagos anticipados", "113": "Impuestos a favor", "114": "Pagos provisionales", "115": "Inventarios",
    "118": "Impuestos acreditables pagados", "119": "Impuestos acreditables por pagar", "120": "Anticipo a proveedores",
    "151": "Terrenos", "152": "Edificios", "153": "Maquinaria y equipo", "154": "Equipo de transporte",
    "155": "Mobiliario y equipo de oficina", "156": "Equipo de cómputo", "164": "Troqueles, moldes y herramental",
    "168": "Maquinaria y equipo de energía", "169": "Otra maquinaria y equipo", "170": "Adaptaciones y mejoras",
    "171": "Depreciación acumulada de activos fijos", "173": "Gastos diferidos", "183": "Amortización acumulada",
    "184": "Depósitos en garantía", "201": "Proveedores", "202": "Cuentas por pagar a corto plazo",
    "204": "Instrumentos financieros a corto plazo", "205": "Acreedores diversos a corto plazo", "206": "Anticipo de clientes",
    "208": "Impuestos trasladados cobrados", "209": "Impuestos trasladados no cobrados",
    "210": "Provisión de sueldos y salarios por pagar", "211": "Provisión de contribuciones de seguridad social por pagar",
    "213": "Impuestos y derechos por pagar", "216": "Impuestos retenidos", "217": "Pagos realizados por cuenta de terceros",
    "251": "Acreedores diversos a largo plazo", "252": "Cuentas por pagar a largo plazo", "253": "Cobros anticipados a largo plazo",
    "301": "Capital social", "304": "Resultado de ejercicios anteriores", "305": "Resultado del ejercicio",
    "401": "Ingresos", "402": "Devoluciones, descuentos o bonificaciones sobre ingresos", "403": "Otros ingresos",
    "501": "Costo de venta", "601": "Gastos generales", "602": "Gastos de venta", "603": "Gastos de administración",
    "613": "Depreciación contable", "614": "Amortización contable", "701": "Gastos financieros",
    "702": "Productos financieros", "703": "Otros gastos", "704": "Otros productos", "899": "Cuentas de orden",
}
CONTRA_ACTIVO = re.compile(r"DEPREC|\bDEP\.? (?!EN |GARANT|A PLAZO|BANC)|\bDEP\.(?=\S)|AMORTIZACION|AMORT\.? ?ACUM|ESTIMACION|RESERVA PARA")


def plano(t):
    t = unicodedata.normalize("NFKD", str(t or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.upper()).strip()


def numero(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    x = str(x).strip().replace("$", "").replace(",", "").replace(" ", "")
    if x in ("", "-"):
        return 0.0
    negativo = x.startswith("(") and x.endswith(")")
    try:
        v = float(x.strip("()"))
    except ValueError:
        return None
    return -v if negativo else v


def _filas(ruta):
    if isinstance(ruta, list):               # ya vienen las filas (una hoja de un libro con varias)
        return ruta
    if str(ruta).lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        hoja = openpyxl.load_workbook(ruta, data_only=True).active
        return [list(f) for f in hoja.iter_rows(values_only=True)]
    for cod in ("utf-8-sig", "latin-1"):
        try:
            with open(ruta, encoding=cod, newline="") as f:
                return [list(r) for r in csv.reader(f)]
        except UnicodeDecodeError:
            continue
    raise ValueError(f"No pude leer {ruta}")


def _columnas(filas):
    """Ubica las columnas. Código y nombre se deducen de los datos (el encabezado
    del código suele venir vacío); los importes, por encabezado o por posición."""
    ancho = max(len(f) for f in filas)
    def cuenta(j, prueba):
        return sum(1 for f in filas if j < len(f) and f[j] is not None and prueba(f[j]))
    es_codigo = lambda v: (bool(CODIGO.match(str(v).strip())) and len(re.sub(r"\D", "", str(v))) >= 3 and not isinstance(v, float)) \
        or (isinstance(v, float) and v.is_integer() and 1000 <= v < 10 ** 12)
    es_texto = lambda v: isinstance(v, str) and re.search(r"[A-Za-z]{3}", v) is not None
    c_cod = max(range(ancho), key=lambda j: cuenta(j, es_codigo))
    c_nom = max((j for j in range(ancho) if j != c_cod), key=lambda j: cuenta(j, es_texto))
    # columnas de importes: las que, en los renglones con cuenta, traen números (las vacías de relleno no cuentan)
    con_cuenta = [f for f in filas if c_cod < len(f) and f[c_cod] is not None and es_codigo(f[c_cod])]
    numericas = []
    for j in range(ancho):
        if j in (c_cod, c_nom):
            continue
        valores = [f[j] for f in con_cuenta if j < len(f) and f[j] is not None and str(f[j]).strip() != ""]
        mismo = lambda x: str(int(x)) if isinstance(x, float) and x.is_integer() else str(x).strip()
        repite = sum(1 for f in con_cuenta if j < len(f) and f[j] not in (None, "") and mismo(f[j]) == mismo(f[c_cod]))
        if repite >= 0.8 * len(con_cuenta):      # el reporte repite el código junto al saldo final: no es un importe
            continue
        numeros = [v for v in valores if not es_texto(v) and isinstance(numero(v), float)]
        if len(numeros) >= max(3, 0.03 * len(con_cuenta)) and len(numeros) >= 0.9 * len(valores):
            numericas.append(j)
    despues = [j for j in numericas if j > min(c_cod, c_nom)]
    col, inicio = {}, 0
    # Saldos partidos en dos columnas, Deudor y Acreedor (la balanza de CONTPAQi y parecidas)
    deudor = acreedor = 0
    fila_partida = None
    for i, fila in enumerate(filas[:25]):
        textos = [plano(c) for c in fila]
        d, a = sum("DEUD" in t for t in textos), sum("ACREE" in t for t in textos)
        if d and a and d + a > deudor + acreedor:
            deudor, acreedor, fila_partida = d, a, i
    if fila_partida is not None and deudor >= 2 and acreedor >= 2 and len(despues) >= 6:
        col = dict(zip(("si_d", "si_a", "cargos", "abonos", "sf_d", "sf_a"), despues[:6]))
    elif fila_partida is not None and deudor == 1 and acreedor == 1:
        # solo el saldo final viene partido: el inicial se deduce (final - cargos + abonos)
        zona = [[plano(c) for c in f] for f in filas[max(0, fila_partida - 1):fila_partida + 2]]
        def donde(claves, excluye=()):
            return next((j for t in zona for j, x in enumerate(t) if any(k in x for k in claves) and not any(k in x for k in excluye)), None)
        hallado = {"cargos": donde(ENCABEZADOS["cargos"], ("DEUD",)), "abonos": donde(ENCABEZADOS["abonos"]),
                   "sf_d": donde(("DEUD",)), "sf_a": donde(("ACREE",))}
        if None not in hallado.values():
            col = hallado
    if not col:
        for i, fila in enumerate(filas[:15]):
            textos = [plano(c) for c in fila]
            hallado = {}
            for campo in ("si", "cargos", "abonos", "sf"):
                for j, t in enumerate(textos):
                    if j not in (c_cod, c_nom) and j not in hallado.values() and any(k in t for k in ENCABEZADOS[campo]):
                        hallado[campo] = j
                        break
            if {"cargos", "abonos"} <= set(hallado):
                col, inicio = hallado, i + 1
                # el reporte rotula solo Cargos y Abonos: el saldo inicial va antes y el final después
                if "si" not in col and col["cargos"] - 1 in numericas:
                    col["si"] = col["cargos"] - 1
                if "sf" not in col and col["abonos"] + 1 in numericas:
                    col["sf"] = col["abonos"] + 1
                break
    if not col:  # sin encabezado útil: los cuatro importes son las primeras cuatro columnas con números
        if len(despues) >= 4:
            col = dict(zip(("si", "cargos", "abonos", "sf"), despues[:4]))
        else:
            base = max(c_cod, c_nom) + 1
            col = {"si": base, "cargos": base + 1, "abonos": base + 2, "sf": base + 3}
    for campo in ("si", "sf"):               # ¿la columna de al lado marca los saldos acreedores con "cr"?
        j = col.get(campo)
        if j is not None and sum(1 for f in con_cuenta if j + 1 < len(f) and plano(f[j + 1]) == "CR") >= 3:
            col["cr_" + campo] = j + 1
    col.update(codigo=c_cod, nombre=c_nom)
    return col, inicio


def segmentos(codigo):
    """'1120-001-000' -> ('1120','001') ; '401.01.01' -> ('401','01','01')"""
    partes = [p for p in re.split(r"[.\- ]+", str(codigo).strip()) if p]
    while len(partes) > 1 and set(partes[-1]) == {"0"}:
        partes.pop()
    return tuple(partes)


def _importe(v):
    """Importe de una celda. Si Excel guardó el número como fecha (pasa al pegar reportes de texto),
    se recupera el número original a partir de la fecha."""
    import datetime
    if isinstance(v, datetime.datetime):
        return (v - datetime.datetime(1899, 12, 30)).total_seconds() / 86400
    if isinstance(v, datetime.date):
        return float((v - datetime.date(1899, 12, 30)).days)
    return numero(v) or 0.0


CODIGO_Y_NOMBRE = re.compile(r"^(\d[\d.\-]*\d|\d)\s+(\S.*)$")


def _separar_codigo(filas):
    """Si la cuenta y su nombre vienen en la misma celda ('101.01 Caja y efectivo'), los separa en dos columnas."""
    mejor, cuantos = None, 0
    for j in range(min(3, max((len(f) for f in filas), default=0))):
        n = sum(1 for f in filas if j < len(f) and isinstance(f[j], str) and CODIGO_Y_NOMBRE.match(f[j].strip()))
        if n > cuantos:
            mejor, cuantos = j, n
    con_algo = sum(1 for f in filas if mejor is not None and mejor < len(f) and str(f[mejor] or "").strip())
    if mejor is None or cuantos < 10 or cuantos < 0.6 * con_algo:
        return filas
    salida = []
    for f in filas:
        f = list(f) + [None] * (mejor + 1 - len(f))
        m = CODIGO_Y_NOMBRE.match(f[mejor].strip()) if isinstance(f[mejor], str) else None
        salida.append(f[:mejor] + ([m.group(1), m.group(2)] if m else [f[mejor], None]) + f[mejor + 1:])
    return salida


def _titulos(cuentas, con_signo, tol, con_negativos=False, solo_saldos=False):
    """Renglones de título, en el orden del archivo. Un renglón agrupa a los que siguen si sus cargos y abonos
    (y su saldo, cuando trae signo) son la suma de ellos. Si los agrupados son sus subcuentas por código es una
    cuenta de mayor normal y se queda; si no lo son, es un título y se devuelve para quitarlo."""
    n = len(cuentas)
    fin, titulos = [0] * n, set()
    negativos = solo_saldos or (con_negativos and any(c["cargos"] < -tol or c["abonos"] < -tol for c in cuentas))
    for i in range(n - 1, -1, -1):               # de abajo hacia arriba: lo de adelante ya está resuelto
        r, fin[i] = cuentas[i], i + 1
        quieto = r["cargos"] + r["abonos"] < tol
        if quieto and (not con_signo or abs(r["sf"]) < tol):
            continue
        if solo_saldos and abs(r["si"]) + abs(r["sf"]) < tol:
            continue
        j, car, abo, si, sf, hijos = i + 1, 0.0, 0.0, 0.0, 0.0, []
        trozos = [p for p in re.split(r"[.\- ]+", r["codigo"]) if p]
        # 2000-000-000 PASIVO: a un código así de redondo le basta con que coincida el saldo final (hay balanzas
        # donde el saldo inicial del título no es la suma de los de sus cuentas)
        muy_redondo = len(trozos) > 1 and trozos[0].endswith("00") and all(set(p) == {"0"} for p in trozos[1:])
        while j < n and len(hijos) < 20000:
            x = cuentas[j]
            car += x["cargos"]; abo += x["abonos"]; si += x["si"]; sf += x["sf"]
            # pasarse del importe del renglón termina la búsqueda, salvo que el archivo traiga importes negativos
            # (una pérdida acumulada dentro del capital): entonces la suma puede volver a bajar, y se sigue mientras
            # las cuentas sean del mismo grupo
            if not solo_saldos and (car > r["cargos"] + tol or abo > r["abonos"] + tol) and not (negativos and x["codigo"][:1] == r["codigo"][:1]):
                break
            if negativos and x["codigo"][:1] != r["codigo"][:1]:
                break
            hijos.append(x)
            j = fin[j]
            # solo_saldos: el sistema neta cargos y abonos de las cuentas de naturaleza contraria al sumar el título,
            # así que solo se le pide que coincidan el saldo inicial y el final (con signo)
            if (solo_saldos and abs(sf - r["sf"]) < tol and (abs(si - r["si"]) < tol or muy_redondo)) or (not solo_saldos
                    and abs(car - r["cargos"]) < tol and abs(abo - r["abonos"]) < tol and (
                    not con_signo or (abs(sf - r["sf"]) < tol and abs(si - r["si"]) < tol))):
                fin[i] = j
                suyas = all(h["seg"][:len(r["seg"])] == r["seg"] and len(h["seg"]) > len(r["seg"]) for h in hijos)
                # un título lleva código "redondo" (1000-000-000, 000-1100) o agrupa a varias cuentas; dos cuentas
                # seguidas con el mismo importe no son título y subcuenta
                partes = [p for p in re.split(r"[.\- ]+", r["codigo"]) if p]
                redondo = len(partes) > len(r["seg"]) or set(partes[0]) == {"0"}
                if not suyas and (redondo or len(hijos) >= 2):
                    titulos.add(id(r))
                break
    return titulos


def _tramos_sin_separador(cuentas):
    """Catálogos que escriben la cuenta de corrido, sin guiones (10201010001 = 102-01-01-0001). Los cortes se
    deducen del propio archivo: hay nivel donde bastantes cuentas terminan en ceros a partir de ahí y tienen
    otras cuentas debajo."""
    codigos = [c["codigo"] for c in cuentas]
    if len(codigos) < 30 or not all(k.isdigit() for k in codigos) or len({len(k) for k in codigos}) != 1 or len(codigos[0]) < 8:
        return
    largo = len(codigos[0])
    por = {c["codigo"]: c for c in cuentas if not c["codigo"].startswith("0")}       # las que empiezan en 0 son títulos
    prefijos = {p: collections.defaultdict(list) for p in range(2, largo)}
    for k in por:
        for p in range(2, largo):
            prefijos[p][k[:p]].append(k)
    def es_padre(k, q):                              # termina en ceros desde q y tiene otras cuentas debajo
        return set(k[q:]) == {"0"} and len(prefijos[q][k[:q]]) > 1
    # Un corte es de verdad si ahí las cuentas suman lo que sus subcuentas. Se prueba de lo más fino a lo más
    # grueso: 10401010010 no es la cuenta de mayor de 10401010011; 10201010000 sí lo es de 10201010001.
    cortes = []
    for p in range(largo - 1, 2, -1):               # el primer tramo trae al menos tres dígitos
        padres = [k for k in por if k[p - 1] != "0" and es_padre(k, p)]
        if len(padres) < 3:
            continue
        bien = 0
        for k in padres:
            hojas = [o for o in prefijos[p][k[:p]] if o != k and not any(es_padre(o, q) for q in cortes)]
            bien += abs(por[k]["cargos"] - sum(por[o]["cargos"] for o in hojas)) < 1 and abs(por[k]["abonos"] - sum(por[o]["abonos"] for o in hojas)) < 1
        if bien >= 0.7 * len(padres):
            cortes.append(p)
    cortes.sort()
    if not cortes:
        return
    for c in cuentas:
        k = c["codigo"]
        c["seg"] = segmentos("-".join(k[a:b] for a, b in zip([0] + cortes, cortes + [largo])))
        c["nivel"] = len(c["seg"])
    # en estos catálogos los renglones que empiezan en 0 (01000000000 ACTIVO CIRCULANTE) son los títulos de grupo
    if len(por) >= 0.9 * len(cuentas):
        cuentas[:] = [c for c in cuentas if not c["codigo"].startswith("0")]


def _de_sap(filas):
    """Balanza de saldos de SAP ('Cta.mayor', 'Arrastre de saldo', 'Saldo per.anteriores', debe y haber del periodo, 'Saldo
    acumulado'): la deja como una balanza común. El saldo inicial del mes es el arrastre del año anterior más lo de los
    periodos anteriores; los saldos vienen con signo. Los renglones de subtotal (*, **, ***) y el bloque de totales se quitan."""
    for i, fila in enumerate(filas[:40]):
        t = [plano(c) for c in fila]
        if not (any(x.startswith("CTA.MAYOR") for x in t) and any(x.startswith("ARRASTRE DE SALDO") for x in t)):
            continue
        def donde(*inicios):
            return next((j for j, x in enumerate(t) if x.startswith(inicios)), None)
        col = {"codigo": donde("CTA.MAYOR"), "nombre": donde("TEXTO"), "arrastre": donde("ARRASTRE DE SALDO"),
               "previo": donde("SALDO PER.ANT", "SALDO PERIODOS ANT"), "debe": donde("PERIODO DE INFORME DEB", "SALDO DEBE"),
               "haber": donde("SALDO HABER", "PERIODO DE INFORME HAB"), "sf": donde("SALDO ACUM")}
        if None in (col["debe"], col["haber"], col["sf"]):
            return filas
        def n(fila, campo):
            j = col[campo]
            v = fila[j] if j is not None and j < len(fila) else None
            if isinstance(v, str) and v.strip().endswith("-"):          # SAP a veces deja el signo al final: 1,234.56-
                v = "-" + v.strip()[:-1]
            return numero(v) or 0.0
        juntas, orden = {}, []
        for fila in filas[i + 1:]:
            if any("T O T A L E S" in plano(c) or "TOTALES" in plano(c) for c in fila[:3]):
                break
            codigo = str(fila[col["codigo"]]).strip() if col["codigo"] < len(fila) else ""
            if isinstance(fila[col["codigo"]] if col["codigo"] < len(fila) else None, float):
                codigo = str(int(fila[col["codigo"]]))
            if not re.match(r"^\d{4,}$", codigo):
                continue
            if codigo not in juntas:                                    # la misma cuenta en dos sociedades se suma
                nombre = str(fila[col["nombre"]]).strip() if col["nombre"] is not None and col["nombre"] < len(fila) else ""
                juntas[codigo] = [codigo, nombre, 0.0, 0.0, 0.0, 0.0]
                orden.append(codigo)
            r = juntas[codigo]
            r[2] += n(fila, "arrastre") + n(fila, "previo")
            r[3] += n(fila, "debe")
            r[4] += n(fila, "haber")
            r[5] += n(fila, "sf")
        if len(orden) >= 5:
            return [["Cuenta", "Nombre", "Saldo inicial", "Cargos", "Abonos", "Saldo final"]] + [juntas[k] for k in orden]
        return filas
    return filas


def _de_odoo(filas):
    """Balanza de comprobación de Odoo: tres bloques de Balance, Débito y Crédito (balance inicial, el mes y balance
    final). El saldo inicial es el Balance del primer bloque, los movimientos son el Débito y Crédito del segundo y
    el saldo final el Balance del tercero, con signo. Los grupos traen el código junto al nombre ('102.01 Bancos
    nacionales'); los títulos de una cifra ('1 Activos') se dejan fuera."""
    for i, fila in enumerate(filas[:12]):
        t = [plano(c).strip() for c in fila]
        bal = [j for j, x in enumerate(t) if x == "BALANCE"]
        if not (t and t[0].startswith("CODIGO") and len(bal) >= 3 and t.count("DEBITO") >= 2):
            continue
        b0, b1, b2 = bal[:3]
        n = lambda fila, j: (numero(fila[j]) if j < len(fila) else None) or 0.0
        salida = [["Cuenta", "Nombre", "Saldo inicial", "Cargos", "Abonos", "Saldo final"]]
        for fila in filas[i + 1:]:
            codigo = str(fila[0]).strip() if fila and fila[0] is not None else ""
            nombre = str(fila[1]).strip() if len(fila) > 1 and fila[1] is not None else ""
            if not codigo:                                         # grupo: el código viene pegado al nombre
                m = re.match(r"^(\d{3}(?:\.\d+)*) (.+)$", nombre)
                if not m:
                    continue
                codigo, nombre = m.group(1), m.group(2)
            elif not re.match(r"^\d{3}(?:\.\d+)*$", codigo):
                continue
            salida.append([codigo, nombre, n(fila, b0), n(fila, b1 + 1), n(fila, b1 + 2), n(fila, b2)])
        return salida if len(salida) > 5 else filas
    return filas


DE_TIPO = re.compile(r"^(ACTIVOS?|PASIVOS?|CAPITAL( CONTABLE)?|INGRESOS?|EGRESOS?|COSTOS?|GASTOS?|RESULTADOS?)$")


def _por_sangria(cuentas):
    """Las mismas cuentas con la jerarquía que marca la sangría del nombre: cada cuenta cuelga de la anterior con
    menos sangría. Los títulos de tipo del primer nivel (Activo, Pasivo, Capital, Ingresos, Egresos) se quitan: no
    son cuentas de mayor. Devuelve None si el archivo no usa sangrías."""
    niveles = sorted({c.get("sangria", 0) for c in cuentas})
    if len(niveles) < 3 or sum(1 for c in cuentas if c.get("sangria", 0) > 0) < 0.7 * len(cuentas):
        return None
    nuevas, pila = [], []
    for c in cuentas:
        while pila and pila[-1]["sangria"] >= c["sangria"]:
            pila.pop()
        n = {**c, "seg": tuple(p["codigo"] for p in pila) + (c["codigo"],)}
        nuevas.append(n)
        pila.append(n)
    if len({n["seg"] for n in nuevas}) < len(nuevas):
        return None                                   # un código repetido bajo el mismo grupo: no es confiable
    primeras = [n for n in nuevas if len(n["seg"]) == 1]
    con_hijas = {n["seg"][0] for n in nuevas if len(n["seg"]) > 1}
    titulos = {n["codigo"] for n in primeras if n["codigo"] in con_hijas}
    if 2 <= len(titulos) <= 9 and sum(1 for n in primeras if n["codigo"] in titulos and DE_TIPO.match(plano(n["nombre"]).strip())) >= 2:
        nuevas = [{**n, "seg": n["seg"][1:] if n["seg"][0] in titulos else n["seg"]} for n in nuevas
                  if not (len(n["seg"]) == 1 and n["codigo"] in titulos)]
    for n in nuevas:
        n["nivel"] = len(n["seg"])
    return nuevas


def _por_prefijo(cuentas):
    """Las mismas cuentas con la jerarquía por prefijo: catálogos sin separadores donde 11 agrupa a 1101 y 1101 a 11011.
    Devuelve None si los códigos no son así."""
    codigos = [c["codigo"] for c in cuentas]
    if len(set(codigos)) < len(codigos) or not all(k.isdigit() for k in codigos) or len({len(k) for k in codigos}) < 2:
        return None
    todos = set(codigos)
    def cadena(k):
        return tuple(k[:n] for n in range(1, len(k)) if k[:n] in todos) + (k,)
    nuevas = [{**c, "seg": cadena(c["codigo"])} for c in cuentas]
    if sum(1 for n in nuevas if len(n["seg"]) > 1) < 0.5 * len(nuevas):
        return None
    for n in nuevas:
        n["nivel"] = len(n["seg"])
    return nuevas


def _titulos_entre_hermanas(cuentas, tol=1.0):
    """Catálogos donde el título de un grupo va al mismo nivel que sus cuentas: 502-300-000 GTOS GENERALES trae la
    suma de 502-301-000, 502-302-000… que le siguen, y la cuenta de mayor 502-000-000 suma solo los títulos. Por los
    tramos del código parecen hermanas y el gasto se contaría dos veces. Se reconoce porque la cuenta de arriba no
    es la suma de sus subcuentas y sí lo es cuando cada título se queda con las cuentas que le siguen."""
    campos = ("cargos", "abonos", "sf")
    hijas = {}
    for c in cuentas:
        if c["padre"]:
            hijas.setdefault(c["padre"], []).append(c)
    por_codigo = {c["codigo"]: c for c in cuentas}
    suma = lambda cs, k: sum(x[k] for x in cs)
    for padre, hs in list(hijas.items()):
        p = por_codigo[padre]
        if p.get("creada") or all(abs(suma(hs, k) - p[k]) < tol for k in ("cargos", "abonos")):
            continue
        grupos, i = [], 0
        while i < len(hs):
            t = hs[i]
            propias = hijas.get(t["codigo"], [])
            if all(abs(t[k]) < tol for k in campos):
                i += 1
                continue
            acumulado, hallado = {k: suma(propias, k) for k in campos}, None
            for j in range(i + 1, len(hs)):
                for k in campos:
                    acumulado[k] += hs[j][k]
                if all(abs(acumulado[k] - t[k]) < tol for k in campos) and (j - i >= 2 or propias):
                    hallado = j
                    break
            if hallado:
                grupos.append((t, hs[i + 1:hallado + 1]))
                i = hallado + 1
            else:
                i += 1
        movidas = {id(x) for _, xs in grupos for x in xs}
        quedan = [h for h in hs if id(h) not in movidas]
        if grupos and all(abs(suma(quedan, k) - p[k]) < tol for k in ("cargos", "abonos")):
            for t, xs in grupos:
                for x in xs:
                    x["padre"] = t["codigo"]


def leer(ruta):
    filas = _separar_codigo(_de_odoo(_de_sap(_filas(ruta))))
    col, inicio = _columnas(filas)
    col.setdefault("codigo", 0)
    col.setdefault("nombre", 1)
    cuentas = []
    for fila in filas[inicio:]:
        def celda(campo):
            j = col.get(campo)
            return fila[j] if j is not None and j < len(fila) else None
        codigo = celda("codigo")
        if isinstance(codigo, float) and codigo.is_integer():
            codigo = int(codigo)                 # la cuenta venía como número: 111002.0
        codigo = str(codigo or "").strip()
        # "3UoP  Utilidad o (Pérdida)": el resultado acumulado que algunos sistemas listan dentro del capital sin
        # darle número de cuenta. Sin él los saldos no cierran
        es_resultado = bool(re.match(r"^\dUOP$", codigo.upper()))
        if not es_resultado and (not CODIGO.match(codigo) or not re.search(r"[1-9A-Za-z]", codigo)):     # 000-0000 no es una cuenta
            continue
        crudo = str(celda("nombre") or "")
        c = {"codigo": codigo, "nombre": crudo.strip(), "seg": segmentos(codigo), "sangria": len(crudo) - len(crudo.lstrip(" "))}
        for campo in ("si", "cargos", "abonos", "sf"):
            c[campo] = _importe(celda(campo))
        for campo in ("si", "sf"):           # saldo acreedor marcado con "cr" en la columna de al lado
            if col.get("cr_" + campo) is not None and plano(celda("cr_" + campo)) == "CR":
                c[campo] = -c[campo]
        if "sf_d" in col:                    # saldos partidos: se llevan a un solo saldo con signo deudor
            c["sf"] = (numero(celda("sf_d")) or 0.0) - (numero(celda("sf_a")) or 0.0)
            c["si"] = (numero(celda("si_d")) or 0.0) - (numero(celda("si_a")) or 0.0) if "si_d" in col else c["sf"] - c["cargos"] + c["abonos"]
        c["nivel"] = len(c["seg"])
        cuentas.append(c)
    _tramos_sin_separador(cuentas)
    # Renglones de título (ACTIVO, Activo a corto plazo, CAPITAL...): agrupan a los que siguen sin ser su cuenta de
    # mayor por código, así que duplican. Se buscan solo si la balanza no cuadra, y se quitan solo si con eso mejora.
    con_signo_leido = "sf_d" in col or col.get("cr_sf") is not None
    def tope_de(lista):
        segs = {c["seg"] for c in lista}
        return [c for c in lista if not any(c["seg"][:k] in segs for k in range(1, len(c["seg"])))]
    def descuadre(lista):
        t = tope_de(lista)
        return abs(sum(c["cargos"] - c["abonos"] for c in t)), (abs(sum(c["sf"] for c in t)) if con_signo_leido else 0.0)
    tope = tope_de(cuentas)
    # Hay sistemas que marcan la jerarquía con la sangría del nombre y no con el código (1010-600-010 "Funcionarios y
    # empleados" agrupa a 1010-600-002, 003…; 1000-000-000 "Activo" a todo el activo). Si por código la balanza no
    # cuadra y por sangría sí, manda la sangría.
    if max(descuadre(cuentas)) >= 1.0:
        por_sangria = _por_sangria(cuentas)
        if por_sangria and max(descuadre(por_sangria)) < 1.0:
            cuentas = por_sangria
            tope = tope_de(cuentas)
        else:
            # o con el puro código, sin separadores: 11 > 1101 > 11011
            por_prefijo = _por_prefijo(cuentas)
            if por_prefijo and max(descuadre(por_prefijo)) < 1.0:
                cuentas = por_prefijo
                tope = tope_de(cuentas)
    en_pesos = all(float(c["cargos"]).is_integer() and float(c["abonos"]).is_integer() for c in tope)
    tol_t = max(1.0, 0.5 * len(tope)) if en_pesos else 1.0
    mov0, sal0 = descuadre(cuentas)
    if mov0 >= tol_t or sal0 >= tol_t:
        # Catálogos que rotulan cada grupo con un renglón en ceros (000-110-000 * DISPONIBLE *, 000-400-000 *** RESULTADOS
        # ACREEDORAS ***) y guardan ahí mismo el capital (000-330-000 Resultado de ejercicios): los rótulos de grupos que
        # ya tienen sus cuentas (1xx, 2xx, 4xx…) son títulos; el capital, que no tiene otras cuentas, se queda.
        normales = {tramo_que_manda(c["seg"])[0] for c in cuentas if set(c["seg"][0]) != {"0"}}
        def grupo_del_rotulo(c):                      # 000-110-000 -> '1'; 000-0100 -> '1'
            t = tramo_que_manda(c["seg"], con_ceros=True).lstrip("0")
            return t[0] if t else ""
        sin_rotulos = [c for c in cuentas if not (len(c["seg"]) > 1 and set(c["seg"][0]) == {"0"} and grupo_del_rotulo(c) in normales)]
        # y dentro del capital que se queda, la que termina en ceros agrupa a las que empiezan igual:
        # 000-0300 CAPITAL > 000-0310 Capital Social > 000-0311 Capital Social
        en_ceros = [c for c in sin_rotulos if len(c["seg"]) == 2 and set(c["seg"][0]) == {"0"}]
        agrupan = {id(c) for c in en_ceros if c["seg"][1].endswith("0") and c["seg"][1].strip("0")
                   and any(o is not c and o["seg"][1].startswith(c["seg"][1].rstrip("0")) for o in en_ceros)}
        if agrupan and max(descuadre([c for c in sin_rotulos if id(c) not in agrupan])) < max(descuadre(sin_rotulos)):
            sin_rotulos = [c for c in sin_rotulos if id(c) not in agrupan]
        if len(sin_rotulos) < len(cuentas) and max(descuadre(sin_rotulos)) < tol_t:
            cuentas = sin_rotulos
            tope = tope_de(cuentas)
            mov0, sal0 = descuadre(cuentas)
    if mov0 >= tol_t or sal0 >= tol_t:
        # Catálogos que rotulan con la centena cerrada (100.000 ACTIVO, 100.001 ACTIVO A CORTO PLAZO, 200.000 PASIVO…)
        # delante de las cuentas 101, 102…: a veces el rótulo ni siquiera suma lo que sus cuentas (500.000 COSTOS en
        # ceros), así que no se le reconoce por importes. Se quitan si con eso la balanza cuadra.
        primeros = {c["seg"][0] for c in cuentas}
        con_detalle = {c["seg"][0] for c in cuentas if len(c["seg"]) > 1 and any(t.strip("0") for t in c["seg"][1:])}
        cerrados = {p for p in primeros if re.fullmatch(r"[1-9]0+", p) and len(p) >= 3 and any(o != p and o[0] == p[0] for o in primeros)}
        # y con subtítulos: 1000 ACTIVO, 1100 Activo Circulante, 2100 Pasivo a Corto Plazo delante de 1101, 1102… Un rótulo
        # no trae subcuentas propias (5000 COSTOS con su detalle 5000-001 sí es una cuenta)
        solos = {p for p in cerrados if p not in con_detalle}
        subtitulos = solos | {p for p in primeros if p.endswith("00") and p not in con_detalle and len(p) >= 4
                              and any(o != p and o[0] == p[0] and not o.endswith("00") for o in primeros)}
        for exacto in (True, False):
            for quitar in (cerrados, solos, subtitulos):
                resto = [c for c in cuentas if c["seg"][0] not in quitar]
                if not quitar or len(resto) == len(cuentas):
                    continue
                mov1, sal1 = descuadre(resto)
                # si no llega a cuadrar del todo (al archivo le falta algo), basta con que los saldos sí cierren y los
                # movimientos mejoren: dejar los rótulos adentro contaría todo dos veces
                if max(mov1, sal1) < tol_t or (not exacto and con_signo_leido and sal0 >= tol_t and sal1 < tol_t and mov1 < mov0):
                    cuentas = resto
                    tope = tope_de(cuentas)
                    mov0, sal0 = mov1, sal1
                    break
            else:
                continue
            break
        mov0, sal0 = descuadre(cuentas)
        if (mov0 >= tol_t or sal0 >= tol_t) and subtitulos:
            # Un rótulo que trae más que las cuentas impresas debajo (5000 COSTOS con 6 millones y solo 5100 Costos, de 600
            # mil, a la vista): ese rótulo es la cuenta, y lo impreso es parte de su detalle. Los demás rótulos se quitan.
            for p in sorted(solos):
                resto = [c for c in cuentas if c["seg"][0] not in subtitulos - {p}]
                bajo_p = [{**c, "seg": (p,) + c["seg"], "nivel": c["nivel"] + 1} if c["seg"][0] != p and c["seg"][0][0] == p[0] else c for c in resto]
                if max(descuadre(bajo_p)) < tol_t:
                    cuentas = bajo_p
                    tope = tope_de(cuentas)
                    mov0, sal0 = descuadre(cuentas)
                    break
    if mov0 >= tol_t or sal0 >= tol_t:
        tol_c = 1.0 if en_pesos else 0.05
        def sin_titulos(lista, titulos):
            return [c for c in lista if id(c) not in titulos]
        # dos maneras de buscarlos: en todo el archivo (títulos a cualquier nivel), o solo entre las cuentas de
        # primer nivel, primero por movimientos y luego, si los saldos traen signo, los que no se movieron
        candidatas = [sin_titulos(cuentas, _titulos(cuentas, con_signo_leido, tol_c))]
        por_tope = sin_titulos(cuentas, _titulos(tope, False, tol_c))
        if con_signo_leido:
            por_tope = sin_titulos(por_tope, _titulos(tope_de(por_tope), True, tol_c))
        candidatas.append(por_tope)
        # y una tercera, para archivos con importes negativos (una pérdida acumulada dentro del capital): la suma
        # de un título puede pasarse y volver a bajar
        if any(c["cargos"] < -tol_c or c["abonos"] < -tol_c for c in cuentas):
            candidatas.append(sin_titulos(cuentas, _titulos(cuentas, con_signo_leido, tol_c, con_negativos=True)))
            por_tope = sin_titulos(cuentas, _titulos(tope, False, tol_c, con_negativos=True))
            if con_signo_leido:
                por_tope = sin_titulos(por_tope, _titulos(tope_de(por_tope), True, tol_c, con_negativos=True))
            candidatas.append(por_tope)
        if con_signo_leido:
            candidatas.append(sin_titulos(cuentas, _titulos(tope, True, tol_c, solo_saldos=True)))
        def sirve(lista):
            mov1, sal1 = descuadre(lista)
            return len(lista) < len(cuentas) and ((mov1 < tol_t and sal1 <= max(tol_t, 0.5 * sal0)) or (mov1 <= 0.01 * mov0 and sal1 <= sal0 + tol_t))
        # entre las dos maneras de siempre, la que mejor cuadra; las de importes negativos solo si aquellas no sirven
        mejor = min(candidatas[:2], key=lambda l: descuadre(l))
        if not sirve(mejor) and len(candidatas) > 2:
            mejor = min(candidatas[2:], key=lambda l: descuadre(l))
        if sirve(mejor):
            cuentas = mejor
    else:
        # También hay balanzas que cuadran CON los títulos adentro: si traen "Activo", "Pasivo", "Capital" y los
        # de resultados, cada lado se cuenta dos veces y la suma sigue dando cero. Se quitan si al quitarlos
        # sigue cuadrando; si no, se dejan como estaban.
        tol_c = 1.0 if en_pesos else 0.05
        def de_titulo(codigo):                   # 100-00-000 Activo, 100-01-000 Activo a corto plazo, 2000-000-000
            trozos = [p for p in re.split(r"[.\- ]+", codigo) if p]
            return len(trozos) > 1 and trozos[0].endswith("00")
        hallados = _titulos(tope, con_signo_leido, tol_c)
        titulos = [c for c in tope if id(c) in hallados and de_titulo(c["codigo"])]
        if titulos:
            # los títulos sin movimiento (300-00-000 Capital) y aquellos donde el sistema neta cargos y abonos de las
            # cuentas de naturaleza contraria (400-00-000 Ingresos, con sus devoluciones) no salen por cargos y
            # abonos: se buscan por saldos
            resto = [c for c in tope if not any(c is t for t in titulos)]
            por_saldos = _titulos(resto, True, tol_c, solo_saldos=True)
            titulos += [c for c in resto if id(c) in por_saldos and de_titulo(c["codigo"])]
            # con el título se van los renglones que cuelgan de él por código (100-01-000 Activo a corto plazo):
            # son subtítulos, porque el importe del título ya es el de las cuentas que le siguen
            segs_t = [c["seg"] for c in titulos]
            sin = [c for c in cuentas if not any(c["seg"][:len(t)] == t for t in segs_t)]
            mov1, sal1 = descuadre(sin)
            if mov1 < tol_t and sal1 < tol_t:
                cuentas = sin
    tope = tope_de(cuentas)
    # un renglón con código que en realidad es el total del reporte (trae la suma de todos los demás)
    car_t, abo_t = sum(c["cargos"] for c in tope), sum(c["abonos"] for c in tope)
    totales = [c for c in tope if c["cargos"] >= 1 and abs(2 * c["cargos"] - car_t) < tol_t and abs(2 * c["abonos"] - abo_t) < tol_t]
    if len(totales) == 1 and len(tope) > 5:
        cuentas = [c for c in cuentas if c is not totales[0]]
    # Reportes donde la cuenta trae solo lo suyo y sus subcuentas van aparte (no es la suma de ellas): la cuenta se
    # lleva a su total y lo propio queda en una subcuenta, para que el árbol sume como en las demás balanzas.
    por_seg0 = {}
    for c in cuentas:
        por_seg0.setdefault(c["seg"], c)
    hijos0 = {}
    for c in cuentas:
        if len(c["seg"]) > 1 and c["seg"][:-1] in por_seg0 and por_seg0[c["seg"][:-1]] is not c:
            hijos0.setdefault(c["seg"][:-1], []).append(c)
    campos = ("si", "cargos", "abonos", "sf")
    distintas = [s_ for s_, hs in hijos0.items() if any(abs(sum(h[k] for h in hs) - por_seg0[s_][k]) > 1 for k in ("cargos", "abonos"))]
    todo = sum(c["cargos"] - c["abonos"] for c in cuentas)
    if hijos0 and len(distintas) >= 0.6 * len(hijos0) and abs(todo) < max(1.0, 1e-6 * sum(c["cargos"] for c in cuentas)):
        propias = []
        for s_ in sorted(hijos0, key=len, reverse=True):       # de abajo hacia arriba
            p = por_seg0[s_]
            if any(abs(p[k]) >= 0.005 for k in campos):
                propias.append({**p, "codigo": p["codigo"] + "-PROPIA", "seg": p["seg"] + ("PROPIA",), "nivel": p["nivel"] + 1, "propia": True})
            for k in campos:
                p[k] += sum(h[k] for h in hijos0[s_])
        cuentas += propias
    # Dentro de esas cuentas en ceros, la que termina en ceros y trae justo lo que suman las que empiezan igual es su
    # agrupadora (000-0300 CAPITAL > 000-0310 Capital Social > 000-0311 Capital Social): no se cuenta dos veces.
    en_ceros = [c for c in cuentas if len(c["seg"]) == 2 and set(c["seg"][0]) == {"0"}]
    def cubre(c, o):
        return o is not c and c["seg"][1].endswith("0") and c["seg"][1].strip("0") and o["seg"][1].startswith(c["seg"][1].rstrip("0"))
    candidatas = [c for c in en_ceros if any(cubre(c, o) for o in en_ceros)]
    agrupadoras = set()
    for c in sorted(candidatas, key=lambda c: -len(c["seg"][1].rstrip("0"))):       # de la más fina a la más gruesa
        suyas = [o for o in en_ceros if cubre(c, o) and id(o) not in agrupadoras]
        if suyas and all(abs(c[k] - sum(o[k] for o in suyas)) < 1 for k in ("si", "sf")):
            agrupadoras.add(id(c))
    if agrupadoras:
        cuentas = [c for c in cuentas if id(c) not in agrupadoras]
    # catálogos que anteponen un tramo de ceros (000-0310 Capital social): ese tramo no dice nada y juntaría
    # todo bajo una sola cuenta "000"; la cuenta se acomoda por el tramo que sigue
    # Ojo: en otros catálogos 000-101-000 es el título "Activo circulante" de las cuentas 1xx que siguen. Solo se
    # acomoda cuando no hay cuentas normales de ese mismo grupo (el capital vive solo en 000-3xx).
    existentes = {c["seg"] for c in cuentas}
    normales = {tramo_que_manda(c["seg"])[0] for c in cuentas if set(c["seg"][0]) != {"0"}}
    for c in cuentas:
        if len(c["seg"]) > 1 and set(c["seg"][0]) == {"0"} and c["seg"][1].strip("0") and c["seg"][1:] not in existentes \
                and tramo_que_manda(c["seg"], con_ceros=True)[0] not in normales:
            existentes.add(c["seg"][1:])
            c["seg"], c["nivel"] = c["seg"][1:], c["nivel"] - 1
    # si la balanza trae solo subcuentas, se crean las cuentas de mayor (suma de sus subcuentas)
    con_mayor = {c["seg"][:1] for c in cuentas if c["nivel"] == 1}
    for primero in sorted({c["seg"][:1] for c in cuentas if c["nivel"] > 1} - con_mayor):
        cuentas.append({"codigo": primero[0], "nombre": SAT.get(primero[0], ""), "seg": primero, "nivel": 1,
                        "si": 0.0, "cargos": 0.0, "abonos": 0.0, "sf": 0.0, "creada": True})
    por_seg = {c["seg"]: c for c in cuentas}
    for c in cuentas:
        c["padre"] = next((por_seg[c["seg"][:k]]["codigo"] for k in range(len(c["seg"]) - 1, 0, -1)
                           if c["seg"][:k] in por_seg), None)
    _titulos_entre_hermanas(cuentas)
    # La balanza cuadra con sus cuentas de mayor, pero a unas cuantas no les alcanzan las subcuentas: el sistema dejó sin
    # imprimir alguna ("Total cuentas no impresas") o hay pólizas directas a la cuenta de mayor. Lo que falta queda en una
    # subcuenta propia, para que el detalle sume lo mismo que la cuenta y nada se pierda al bajar de nivel. Se sigue avisando.
    if max(descuadre(cuentas)) < 1.0:
        por_cod, hijas = {c["codigo"]: c for c in cuentas}, {}
        for c in cuentas:
            if c["padre"]:
                hijas.setdefault(c["padre"], []).append(c)
        faltantes = []
        for cod, hs in hijas.items():
            p = por_cod[cod]
            if p.get("creada"):
                continue
            falta = {k: p[k] - sum(h[k] for h in hs) for k in ("si", "cargos", "abonos", "sf")}
            # lo que falta tiene que ser una cuenta de verdad: su saldo final sale de su inicial y sus movimientos
            coherente = min(abs(falta["si"] + falta["cargos"] - falta["abonos"] - falta["sf"]),
                            abs(falta["si"] - falta["cargos"] + falta["abonos"] - falta["sf"])) < 1
            if any(abs(v) > 1 for v in falta.values()) and coherente:
                faltantes.append({**p, **falta, "codigo": cod + "-PROPIA", "seg": p["seg"] + ("PROPIA",), "nivel": p["nivel"] + 1,
                                  "padre": cod, "propia": True, "faltante": True})
        # Si a una cuenta le sobra justo lo que a su madre le falta, la cifra mala es la de esa cuenta intermedia (5100
        # Costos impresa con menos de lo que suman sus subcuentas, que es lo que dice 5000 COSTOS): se corrige con la
        # suma de sus subcuentas y no se inventa nada.
        por_madre = {f_["padre"]: f_ for f_ in faltantes}
        for f_ in list(faltantes):
            media = por_cod[f_["padre"]]
            arriba = por_madre.get(media["padre"])
            if arriba and all(abs(f_[k] + arriba[k]) < 1 for k in ("si", "cargos", "abonos", "sf")):
                for k in ("si", "cargos", "abonos", "sf"):
                    media[k] -= f_[k]
                faltantes = [x for x in faltantes if x is not f_ and x is not arriba]
        if len(faltantes) <= 0.4 * max(1, len(hijas)):       # si son casi todas, es otra cosa: no se inventa nada
            cuentas += faltantes
    padres = {c["padre"] for c in cuentas}
    por_codigo = {c["codigo"]: c for c in cuentas}
    for c in cuentas:
        c["hoja"] = c["codigo"] not in padres
        raiz = c
        while raiz["padre"]:
            raiz = por_codigo[raiz["padre"]]
        c["mayor"] = raiz["codigo"]
        c["tipo"] = tipo_de(tramo_que_manda(c["seg"]))
    # ¿la balanza trae los saldos con signo (pasivo en negativo)? Entonces los saldos de las cuentas
    # de último nivel suman cero; en una balanza con saldos en su naturaleza, no.
    hojas = [c for c in cuentas if c["hoja"] and not c.get("creada")]
    tol = tolerancia(cuentas)
    # las balanzas que el propio agente arma de un libro mayor lo dicen en su encabezado: ahí no hay que adivinar,
    # y adivinar falla cuando al libro le faltan saldos iniciales y por eso no suma cero
    declarado = any(plano(c).strip() == "CON SIGNO" for f in filas[:3] for c in f)
    con_signo = declarado or "sf_d" in col or col.get("cr_sf") is not None or (bool(hojas) and abs(sum(c["sf"] for c in hojas)) < tol and abs(sum(c["si"] for c in hojas)) < tol
                                  and any(c["sf"] < 0 for c in hojas))
    for c in sorted(cuentas, key=lambda c: c["nivel"]):  # primero los padres: los hijos sin movimiento heredan
        c["naturaleza"] = "D" if c.get("creada") or con_signo else _naturaleza(c, por_codigo)
    for c in cuentas:
        if c.get("creada"):       # la cuenta creada se lleva en saldo deudor: suma con signo de sus subcuentas
            for h in (x for x in cuentas if x["hoja"] and x["mayor"] == c["codigo"]):
                signo = 1 if h["naturaleza"] == "D" else -1
                c["si"] += signo * h["si"]; c["sf"] += signo * h["sf"]
                c["cargos"] += h["cargos"]; c["abonos"] += h["abonos"]
    for c in cuentas:
        # saldo con signo deudor (activo +, pasivo y capital -) y movimiento con signo de resultado
        c["saldo_deudor"] = c["sf"] if c["naturaleza"] == "D" else -c["sf"]
        c["resultado_mes"] = c["abonos"] - c["cargos"]
    return cuentas


def tolerancia(cuentas):
    """Pesos de diferencia que se aceptan en un cuadre. Si el archivo viene redondeado a pesos,
    cada cuenta puede traer hasta 50 centavos de redondeo."""
    hojas = [c for c in cuentas if c.get("hoja", True) and not c.get("creada")]
    redondeado = all(float(c[k]).is_integer() for c in hojas for k in ("si", "cargos", "abonos", "sf"))
    return max(1.0, 0.5 * len(hojas)) if redondeado and hojas else 1.0


def tramo_que_manda(seg, con_ceros=False):
    """El tramo del código que dice qué tipo de cuenta es. Casi siempre el primero; en catálogos que anteponen
    ceros (000-0310 Capital social, 000-330-000 Resultado de ejercicios anteriores) es el segundo."""
    tramo = seg[1] if con_ceros and len(seg) > 1 and set(seg[0]) == {"0"} and seg[1].strip("0") else seg[0]
    if tramo.startswith("0") and tramo.strip("0") and tramo.isdigit():
        tramo = tramo.lstrip("0")
        tramo += "0" * max(0, 3 - len(tramo))
    return tramo


def tipo_de(primer_segmento):
    """Catálogo del SAT (primer segmento de 3 dígitos): 1-3 balance, 4-7 resultados, 8 orden.
    Catálogos de 4 dígitos: 1-3 balance, 4-8 resultados, 9 orden."""
    d = primer_segmento[0]
    if len(primer_segmento) >= 6 and primer_segmento.startswith("999"):
        return "resultados"                      # diferencias de caja que Odoo crea solo
    if d in "123":
        return "balance"
    limite = "4567" if len(primer_segmento) == 3 else "45678"
    return "resultados" if d in limite else "orden"


def _aritmetica(c):
    """Naturaleza que se deduce de saldo final = inicial ± movimientos; None si no se puede saber."""
    deudora = abs(c["si"] + c["cargos"] - c["abonos"] - c["sf"]) < 0.01
    acreedora = abs(c["si"] + c["abonos"] - c["cargos"] - c["sf"]) < 0.01
    return ("D" if deudora else "A") if deudora != acreedora else None


def _naturaleza(c, por_codigo):
    if _aritmetica(c):
        return _aritmetica(c)
    # sin movimiento no se puede saber por la aritmética: se hereda del padre o se deduce por el tipo
    if c["padre"] and not por_codigo[c["padre"]].get("creada"):
        return por_codigo[c["padre"]]["naturaleza"]
    d = tramo_que_manda(c["seg"])[0]
    if d == "1":
        return "A" if CONTRA_ACTIVO.search(plano(por_codigo[c["mayor"]]["nombre"])) else "D"
    if d in "23":
        return "A"
    if d == "4":
        return "D" if re.search(r"DEVOLUC|DESCUENT|REBAJA", plano(por_codigo[c["mayor"]]["nombre"])) else "A"
    return "A" if d in "78" and re.search(r"PRODUCTO|INGRESO|UTILIDAD|GANANCIA", plano(c["nombre"])) else "D"


def revisar(cuentas):
    """Revisiones de la balanza. Devuelve lista de (nombre, ok, detalle)."""
    if not cuentas:
        return [("Se leyeron cuentas", False, "no encontré ninguna cuenta en el archivo")]
    r = []
    mayores = [c for c in cuentas if not c["padre"]]
    tol = tolerancia(cuentas)
    nota = f" (archivo redondeado a pesos: se aceptan hasta {tol:,.0f})" if tol > 1 else ""
    car, abo = sum(c["cargos"] for c in mayores), sum(c["abonos"] for c in mayores)
    r.append(("Cargos = Abonos", abs(car - abo) < tol, f"cargos {car:,.2f} / abonos {abo:,.2f}{nota}"))
    saldo = sum(c["saldo_deudor"] for c in mayores)
    pista = ""
    if abs(saldo) >= tol and abs(car - abo) < tol:
        # con los movimientos cuadrados, la diferencia ya venía desde el saldo inicial: falta una cuenta de balance que no
        # se movió. Lo más común: el sistema reinició los resultados del año y no pasó el resultado anterior al capital.
        pista = (". Es la misma al inicio y al final del mes: falta una cuenta de balance que no se movió; lo más común es el "
                 "resultado del ejercicio anterior sin traspasar al capital")
    r.append(("Saldos deudores = acreedores", abs(saldo) < tol, f"diferencia {saldo:,.2f}{nota}{pista}"))
    malas = []
    hijos = {}
    for c in cuentas:
        if c["padre"]:
            hijos.setdefault(c["padre"], []).append(c)
    por_codigo = {c["codigo"]: c for c in cuentas}
    apartadas = 0
    for padre, hs in hijos.items():
        p = por_codigo[padre]
        if any(h.get("faltante") for h in hs):
            apartadas += 1
            malas.append(f"{padre} {p['nombre']}")
            continue
        for campo in ("cargos", "abonos", "saldo_deudor"):
            if abs(sum(h[campo] for h in hs) - p[campo]) > 1:
                malas.append(f"{padre} {p['nombre']} ({campo})")
                break
    r.append(("Cada cuenta = suma de sus subcuentas", not malas,
              f"{len(hijos)} cuentas con subcuentas" if not malas else "no suman: " + "; ".join(malas[:8])
              + (f". En {apartadas} la diferencia quedó en una subcuenta propia, para no perderla" if apartadas else "")))
    raros = [c["codigo"] for c in cuentas
             if abs(c["si"] + c["cargos"] - c["abonos"] - c["sf"]) > 0.01
             and abs(c["si"] + c["abonos"] - c["cargos"] - c["sf"]) > 0.01]
    r.append(("Saldo final = inicial ± movimientos", not raros,
              f"{len(cuentas)} cuentas" if not raros else "no cuadran: " + ", ".join(raros[:8])))
    return r
