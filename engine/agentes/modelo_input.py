"""Lee la pestaña FINANCIAL INPUT de un modelo de Monthly (xlsx o csv) para
comparar contra lo que arma el agente y para aprender el mapa de un cliente."""
import datetime, re
from balanza import _filas, numero, plano

TITULOS = {"Ingreso": "Ingreso", "Costo": "Costo", "Gasto": "Gasto", "Otras Cuentas": "Otras Cuentas",
           "Activo": "Activo", "Pasivo y Capital": "Pasivo y Capital"}
NO_CUENTA = {"Efectivo", "Limpiezas", "Tipo de limpieza", "Nombre original", "Total", "Total Activos", "Total Pasivos"}
MESES = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def _fecha(v):
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime("%Y-%m")
    t = str(v or "").strip()
    m = re.match(r"(\d{1,2})-([A-Za-z]{3})-(\d{2})$", t)
    if m and m.group(2).lower() in MESES:
        return f"20{m.group(3)}-{MESES[m.group(2).lower()]:02d}"
    m = re.match(r"(20\d{2})-(\d{2})-\d{2}", t)             # la fecha llegó como texto: 2025-01-31
    return f"{m.group(1)}-{m.group(2)}" if m else None


def _hoja_input(ruta):
    """Las filas de la pestaña Input de un modelo. Un Excel con varias pestañas se abre en la que se llama Input
    (o FINANCIAL INPUT); si no hay una así, en la primera, como siempre."""
    if isinstance(ruta, list) or not str(ruta).lower().endswith((".xlsx", ".xlsm")):
        return _filas(ruta)
    import openpyxl
    wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
    nombre = next((n for n in wb.sheetnames if plano(n) in ("INPUT", "FINANCIAL INPUT")), None) \
        or next((n for n in wb.sheetnames if "INPUT" in plano(n)), None)
    ws = wb[nombre] if nombre else wb.worksheets[0]
    ws.reset_dimensions()
    return [list(f) for f in ws.iter_rows(values_only=True)]


def _columnas_de(encabezado, por_defecto=None):
    """Dónde viene cada dato en una tabla del Input, por su fila de encabezado (Fila, Nombre original, …). La
    plantilla ha cambiado: las versiones viejas no traen Concepto ni Negocio y los meses empiezan antes. Solo
    cuenta la primera vez que aparece cada rótulo: a la derecha hay otras tablas con los mismos nombres."""
    col = {"meses": {}}
    rotulos = (("original", lambda t: t == "NOMBRE ORIGINAL"), ("nombre", lambda t: t.startswith("NOMBRE IDENT")),
               ("codigo", lambda t: t.startswith("CODIGO")), ("categoria", lambda t: t.startswith("CATEGORIA")),
               ("segmento", lambda t: "SEGMENTO" in t), ("concepto", lambda t: t.startswith("CONCE")), ("negocio", lambda t: t == "NEGOCIO"))
    for j, v in enumerate(encabezado):
        if _fecha(v):
            col["meses"].setdefault(_fecha(v), j)
        elif isinstance(v, str) and not col["meses"]:          # los rótulos van antes de los meses
            t = plano(v)
            for k, es in rotulos:
                if k not in col and es(t):
                    col[k] = j
                    break
    if not col["meses"] and por_defecto:               # el encabezado no trae fechas (trae T1-2022…): valen las de arriba
        col["meses"] = dict(por_defecto)
    return col if {"original", "categoria"} <= set(col) and col["meses"] else None


SECCION_PLATAFORMA = {"INGRESO": "Ingreso", "COSTO": "Costo", "GASTO": "Gasto", "OTRAS CUENTAS": "Otras Cuentas", "CAPITAL": "Pasivo y Capital"}


def _de_plataforma(ruta):
    """El 'Modelo Plataforma' no trae pestaña Input: las cuentas vienen en la hoja DATA, una por renglón, con
    Concepto 1 (el nombre), Código, Tipo, Sección, Categoría, Subcategoría, Negocio y un mes por columna.
    Tipo dice si el renglón es contable o una limpieza del analista: eso se conserva en 'limpieza'."""
    if isinstance(ruta, list) or not str(ruta).lower().endswith((".xlsx", ".xlsm")):
        return None
    import openpyxl
    wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
    if any("INPUT" in plano(n) for n in wb.sheetnames) or "DATA" not in wb.sheetnames:
        return None
    ws = wb["DATA"]
    ws.reset_dimensions()
    filas = [list(f) for f in ws.iter_rows(values_only=True)]
    if not filas:
        return None
    enc = [plano(v) if isinstance(v, str) else v for v in filas[0]]
    if "CONCEPTO 1" not in enc or "SECCION" not in enc:
        return None
    col = {k: enc.index(t) for k, t in (("nombre", "CONCEPTO 1"), ("codigo", "CODIGO"), ("tipo", "TIPO"), ("seccion", "SECCION"),
                                        ("categoria", "CATEGORIA"), ("concepto", "SUBCATEGORIA"), ("negocio", "NEGOCIO")) if t in enc}
    meses = {}
    for j, v in enumerate(filas[0]):
        if _fecha(v):
            meses.setdefault(_fecha(v), j)
    renglones = []
    for i, f in enumerate(filas[1:], start=2):
        dato = lambda k: (f[col[k]] if k in col and col[k] < len(f) else None)
        t = plano(str(dato("seccion") or ""))
        seccion = SECCION_PLATAFORMA.get(t) or ("Activo" if t.startswith("ACTIVO") else "Pasivo y Capital" if t.startswith("PASIVO") else None)
        if not seccion or not dato("nombre"):
            continue
        codigo = str(dato("codigo")).strip() if dato("codigo") not in (None, "") else None
        renglones.append({"fila": i, "seccion": seccion, "nombre": str(dato("nombre")).strip(),
                          "codigo": codigo if codigo and re.match(r"\d{3}[\d.\-]*$", codigo) else None,
                          "categoria": dato("categoria"), "segmento": None, "concepto": dato("concepto") or None,
                          "negocio": dato("negocio") or None, "limpieza": plano(str(dato("tipo") or "")) == "LIMPIEZA",
                          "valores": {m: (numero(f[j]) if j < len(f) else None) or 0.0 for m, j in meses.items()}})
    return renglones


def leer(ruta):
    de_plataforma = _de_plataforma(ruta)
    if de_plataforma is not None:
        return de_plataforma
    filas = [list(f) + [None] * (60 - len(f)) for f in _hoja_input(ruta)]
    limpio = lambda v: v.strip() if isinstance(v, str) else v
    # hay modelos con una columna vacía de más a la izquierda: toda la hoja va recorrida un lugar
    corrida = next((j for f in filas[:60] for j in (2, 3) if limpio(f[j]) in ("EoP", "Fila") and f[1] in (None, "")), None)
    if corrida:
        filas = [f[corrida - 1:] + [None] * (corrida - 1) for f in filas]
    eop = next((f for f in filas[:6] if limpio(f[1]) == "EoP"), None)
    meses_arriba = {_fecha(v): j for j, v in enumerate(eop or []) if 7 <= j <= 120 and _fecha(v)}
    if not meses_arriba:
        # las fechas de EoP son fórmulas y el archivo se guardó sin calcularlas: solo quedó escrita la primera,
        # en el renglón BoP. De ahí en adelante es un mes por columna
        bop = next((f for f in filas[:6] if limpio(f[1]) == "BoP"), None)
        j0 = next((j for j, v in enumerate(bop or []) if 7 <= j <= 120 and _fecha(v)), None)
        if j0 is not None:
            anio, mes = (int(x) for x in _fecha(bop[j0]).split("-"))
            usadas = {j for f in filas for j, v in enumerate(f[:200]) if j >= j0 and isinstance(v, (int, float)) and not isinstance(v, bool)}
            ancho = j0
            while ancho + 1 in usadas:                  # hasta la primera columna sin ningún número: ahí acaban los meses
                ancho += 1
            for j in range(j0, min(ancho, j0 + 119) + 1):
                meses_arriba[f"{anio + (mes - 1 + j - j0) // 12}-{(mes - 1 + j - j0) % 12 + 1:02d}"] = j
    # la disposición de siempre; cada tabla puede traer la suya en su fila de encabezado
    fija = {"original": 2, "nombre": 3, "codigo": 4, "categoria": 5, "segmento": 6, "concepto": 7, "negocio": 8,
            "meses": meses_arriba}
    del_titulo = None
    col = dict(fija)
    seccion, renglones = None, []
    # modelo de un grupo: la columna Negocio dice de qué empresa es cada renglón
    por_negocio = any(limpio(f[1]) == "Fila" and any(limpio(v) == "Negocio" for v in f[2:12]) for f in filas)
    for i, f in enumerate(filas):
        f = [limpio(v) for v in f]
        if f[1] == "Fila":
            col = _columnas_de(f, del_titulo or fija["meses"]) or dict(fija)
            if not col["meses"]:
                col["meses"] = fija["meses"]
            primera = min(col["meses"].values(), default=99)
            ocupadas = {v for k, v in col.items() if k != "meses"}
            for k in ("nombre", "codigo", "segmento", "concepto", "negocio"):     # un encabezado sin rótulo: donde siempre
                if k not in col and fija[k] < primera and fija[k] not in ocupadas:
                    col[k] = fija[k]
            continue
        c_cat, c_nom, c_cod = col["categoria"], col.get("nombre", 3), col.get("codigo", 4)
        sigue_encabezado = i + 1 < len(filas) and limpio(filas[i + 1][1]) == "Fila"
        con_fechas = _fecha(filas[i][9]) is not None or _fecha(filas[i][7]) is not None
        if f[2] in TITULOS and f[c_cat] in (None, "") and f[3] in (None, "") and f[4] != "[$]" and (not con_fechas or sigue_encabezado):
            seccion = TITULOS[f[2]]
            # plantilla vieja: las fechas vienen en el renglón del título y el encabezado solo trae los trimestres
            del_titulo = {_fecha(v): j for j, v in enumerate(filas[i]) if 6 <= j <= 120 and _fecha(v)} if con_fechas else None
            continue
        if f[2] in ("Summary", "BALANCE GENERAL", "ESTADO DE RESULTADOS", "Limpiezas Detalle", "Presupuesto") or \
                (isinstance(f[2], str) and f[2].startswith("(6)")):
            seccion = None
        if not seccion or f[2] in NO_CUENTA or not f[c_cat]:
            continue
        nombre = f[c_nom] or f[2]
        if not nombre or re.match(r"\(\d+\)", str(f[2] or "")):
            continue
        codigo = next((str(v) for v in (f[c_cod], f[2]) if isinstance(v, str) and re.match(r"\d{3}[\d.\-]+$", v)), None)
        if not codigo:                                   # "Bancos  [102]": el código viene en el nombre
            m = re.search(r"\[(\d{3,4})\]\s*$", str(nombre))
            codigo = m.group(1) if m else None
        renglones.append({"fila": i + 1, "seccion": seccion, "nombre": str(nombre), "codigo": codigo,
                          "categoria": f[c_cat], "segmento": (f[col["segmento"]] or None) if "segmento" in col else None,
                          "concepto": (f[col["concepto"]] or None) if "concepto" in col else None,
                          "negocio": (f[col["negocio"]] or None) if por_negocio and "negocio" in col else None,
                          "valores": {m: (numero(f[j]) if j < len(f) else None) or 0.0 for m, j in col["meses"].items()}})
    return renglones


def aprender_mapa(renglones_input, cuentas, armado, mes, cliente, nivel_balance=1):
    """Liga cada renglón del Input con su cuenta de la balanza (por código si lo trae;
    si no, por nombre, sección y valor del mes) y devuelve el mapa del cliente."""
    libres = {r["codigo"]: r for r in armado if r["codigo"]}
    existentes = {c["codigo"]: c for c in cuentas}
    mapa = {"cliente": cliente, "nivel_balance": nivel_balance, "aprendido_de": mes, "cuentas": {}, "ajustes": []}
    sin_cuenta, ligas = [], {}
    codigos_input = {r["codigo"] for r in renglones_input if r["codigo"]}
    # Los renglones sin código se ligan por nombre. Cuando el modelo repite un nombre (Comisiones en costo y en gasto,
    # tres 'Arrendamientos'), primero se ligan los que traen el mismo importe que su cuenta y después los demás:
    # así un renglón en ceros no se queda con la cuenta que le toca a otro
    def exacto(ri):
        v = ri["valores"].get(mes, 0.0)
        return abs(v) >= 1 and any(plano(a["nombre"]) == plano(ri["nombre"]) and abs(abs(a["valor"]) - abs(v)) < 1 for a in libres.values())
    con_codigo = [ri for ri in renglones_input if ri["codigo"] and (ri["codigo"] in libres or ri["codigo"] in existentes)]
    resto = [ri for ri in renglones_input if not any(ri is x for x in con_codigo)]
    primero = [ri for ri in resto if exacto(ri)]
    orden = con_codigo + primero + [ri for ri in resto if not any(ri is x for x in primero)]
    for ri in orden:
        if ri["nombre"] == "Utilidades acumuladas":
            continue
        v = ri["valores"].get(mes, 0.0)
        bg = ri["seccion"] in ("Activo", "Pasivo y Capital")
        if ri["codigo"] and ri["codigo"] in libres:
            cand = [libres[ri["codigo"]]]
        elif ri["codigo"] and ri["codigo"] in existentes:   # el analista la puso a otro nivel que la regla
            c = existentes[ri["codigo"]]
            arriba, p = False, c["padre"]
            while p and not arriba:
                arriba, p = p in codigos_input, existentes[p]["padre"]
            if arriba and abs(v) < 1:       # renglón en ceros de una subcuenta cuya cuenta de mayor ya está: no se parte la cuenta por él
                continue
            mapa["cuentas"][c["codigo"]] = {"nombre": c["nombre"], "seccion": ri["seccion"], "categoria": ri["categoria"],
                                            "segmento": ri["segmento"], "concepto": ri["concepto"]}
            ligas[c["codigo"]] = ri
            continue
        else:
            cand = [a for a in libres.values() if plano(a["nombre"]) == plano(ri["nombre"])
                    and (a["seccion"] in ("Activo", "Pasivo y Capital")) == bg]
        if not cand:
            # un renglón de balance sin cuenta solo es ajuste fijo si el analista lo nombró como limpieza o ajuste;
            # si no, es un renglón que no se pudo ligar (nombre distinto al de la cuenta) y se reporta
            es_ajuste = bg and abs(v) >= 1 and re.search(r"LIMPIEZA|AJUSTE", plano(ri["nombre"]))
            (mapa["ajustes"] if es_ajuste else sin_cuenta).append(
                {"seccion": ri["seccion"], "nombre": ri["nombre"], "categoria": ri["categoria"], "valor": v})
            continue
        a = min(cand, key=lambda a: (abs(abs(a["valor"]) - abs(v)) >= 1, a["seccion"] != ri["seccion"], a["codigo"]))
        if not ri["codigo"] and abs(v) < 1 and abs(a["valor"]) >= 1 and a["seccion"] != ri["seccion"]:
            continue                        # renglón en ceros de otra sección: no se cambia de lugar una cuenta con saldo por él
        del libres[a["codigo"]]
        ligas[a["codigo"]] = ri
        mapa["cuentas"][a["codigo"]] = {"nombre": a["nombre"], "seccion": ri["seccion"], "categoria": ri["categoria"],
                                        "segmento": ri["segmento"], "concepto": ri["concepto"]}
    return mapa, sin_cuenta, ligas
