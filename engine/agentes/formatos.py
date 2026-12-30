"""Reconoce en qué formato llegó el crudo de un cliente y lo lleva a la balanza de un mes.

Cada cliente manda su contabilidad como la tiene. Aquí vive el catálogo de formatos
que el agente ya conoce: cómo se reconoce cada uno y con qué lector se lee. Todos
terminan en lo mismo (la balanza de un mes), y de ahí en adelante el proceso es uno solo.

Dar de alta un formato nuevo = agregar su firma en `detectar`, su lector, una prueba
con un archivo real y su renglón en FORMATOS.md.

  python3 formatos.py archivo            # dice qué formato es y qué trae
"""
import csv, datetime, os, re, sys, tempfile
import balanza
from balanza import numero, plano

MESES_EN = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
MESES_ES = {m: i + 1 for i, m in enumerate("ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC".split())}
CODIGO = re.compile(r"^\d{3,4}([.\-]\d{2,4}){1,4}$|^\d{2}([.\-]\d{2,4}){2,4}$")
CODIGO_SIMPLE = re.compile(r"^\d{3,4}$")
CODIGO_SAT = re.compile(r"^\d{3}(\.\d{2}){0,2}$")

# formato -> (descripción, estado del lector)
FORMATOS = {
    "balanza_mensual": ("Balanza de comprobación de un mes (saldo inicial, cargos, abonos, saldo final)", "listo"),
    "balanzas_por_mes": ("Balanzas de varios meses en una hoja: cuentas hacia abajo, un mes por columna", "listo"),
    "mayor_odoo": ("Libro mayor de Odoo: movimientos por cuenta con Debe y Haber", "listo"),
    "mayor_contpaqi": ("Libro Mayor de CONTPAQi: por cuenta, saldo inicial, movimientos y total", "listo"),
    "auxiliar_coi": ("Auxiliares de Aspel COI: por cuenta, 'Cuenta : …' y sus movimientos con saldo", "listo"),
    "modelo_eeff": ("Modelo del skill procesador-auxiliares-eeff (hoja BD por cuenta y mes)", "lector sin probar con un archivo real"),
    "auxiliar_contpaqi": ("Auxiliar de CONTPAQi (Movimientos, Auxiliares del Catálogo): por cuenta, saldo inicial y movimientos", "listo"),
    "base_plana": ("Base plana de movimientos: un renglón por movimiento con su cuenta, fecha, cargos y abonos", "listo"),
    "estados_por_mes": ("Balance general y Estado de resultados por mes que imprime el sistema (sin balanza): un mes por columna", "listo"),
    "auxiliar_anual": ("Auxiliar anual de otro sistema (hoja Page 1)", "reconocido; se procesa con el skill de los financieros"),
    "consolidado_financieros": ("Archivo de trabajo de los financieros (Estado de Resultados y Balance por mes)", "reconocido; no es crudo, usar el libro mayor"),
    "modelo_monthly": ("Pestaña del modelo de Monthly (Input, Cálculos u Output)", "reconocido; no es crudo, sirve para comparar"),
    "desconocido": ("Formato que el agente todavía no conoce", "hay que darlo de alta"),
}


def _hojas(ruta, max_filas=400):
    """[(nombre de hoja, primeras filas)] de un Excel o un CSV."""
    if isinstance(ruta, list):
        return [("", ruta[:max_filas])]
    if str(ruta).lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
        salida = []
        for ws in wb.worksheets:
            ws.reset_dimensions()
            filas = []
            for f in ws.iter_rows(values_only=True):
                filas.append(list(f))
                if len(filas) >= max_filas:
                    break
            salida.append((ws.title, filas))
        return salida
    for cod in ("utf-8-sig", "latin-1"):
        try:
            with open(ruta, encoding=cod, newline="") as f:
                filas = []
                for fila in csv.reader(f):
                    filas.append(fila)
                    if len(filas) >= max_filas:
                        break
                return [("", filas)]
        except UnicodeDecodeError:
            continue
    raise ValueError(f"No pude leer {ruta}")


def _t(v):
    return "" if v is None else str(v).strip()


def mes_de(v):
    """'2025-08' a partir de 'Aug-25', 'Ago-25', '2025-08' o una fecha; None si no es un mes."""
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime("%Y-%m")
    t = _t(v)
    m = re.match(r"^([A-Za-z]{3})[\-/ ](\d{2})$", t)
    if m:
        n = MESES_EN.get(m.group(1).upper()) or MESES_ES.get(m.group(1).upper())
        return f"20{m.group(2)}-{n:02d}" if n else None
    m = re.match(r"^(20\d{2})-(\d{2})$", t)
    return f"{m.group(1)}-{m.group(2)}" if m else None


def _fila_de_meses(filas):
    """(índice, {mes: columna}) de la fila que rotula los meses, si la hay."""
    for i, f in enumerate(filas[:25]):
        cols = {}
        for j, c in enumerate(f):
            m = mes_de(c)
            if m and m not in cols:
                cols[m] = j
        if len(cols) >= 4:
            return i, cols
    return None, {}


def _una_hoja(nombre, filas):
    vacias = 0                                   # según con qué se abra el Excel, la hoja trae columnas vacías al inicio
    while vacias < 6 and filas and not any(_t(f[vacias]) for f in filas if vacias < len(f)):
        vacias += 1
    if vacias:
        filas = [f[vacias:] for f in filas]
    import estados_mes
    import estados_codigo
    if estados_mes.leer_hoja(filas, nombre) or estados_mes.es_de_un_mes(filas) or estados_codigo.leer_hoja(filas, nombre):
        return "estados_por_mes"
    celdas = {_t(c) for f in filas[:60] for c in f if _t(c)}
    planas = {plano(c) for c in celdas}
    titulos = {plano(c) for f in filas for c in f[:3] if _t(c)}
    if plano(nombre).startswith("BD-"):
        return "modelo_eeff"
    if ({"Debe", "Haber", "Fecha"} <= celdas or {"Débito", "Crédito", "Fecha"} <= celdas) and ("Código" in celdas or "Versión Odoo" in celdas):
        return "mayor_odoo"
    import auxiliar_coi
    if auxiliar_coi.es_auxiliar(filas):
        return "auxiliar_coi"
    if any(c.startswith("Saldo inicial :") for c in {_t(x) for f in filas for x in f}):
        import contpaqi
        return "mayor_contpaqi" if contpaqi.es_libro_mayor(filas) else "auxiliar_contpaqi"
    import contpaqi
    if contpaqi.es_libro_mayor(filas):               # condensado: saldo inicial al lado de la cuenta y un renglón por periodo
        return "mayor_contpaqi"
    import base_plana
    if base_plana.es_base_plana(filas):
        return "base_plana"
    if plano(nombre) == "PAGE 1":
        return "auxiliar_anual"
    if "EOP" in planas and ("FINANCIAL INPUT" in planas or "OUTPUT" in planas or "ESTADO DE RESULTADOS" in planas
                            or any(p.startswith("# QUARTER") for p in planas)):
        return "modelo_monthly"
    if any(p.startswith("CTA.MAYOR") for p in planas) and any(p.startswith("ARRASTRE DE SALDO") for p in planas):
        return "balanza_mensual"                     # balanza de saldos de SAP: balanza.leer la acomoda
    con_codigo = [f for f in filas if any(CODIGO.match(_t(c)) for c in f[:3])]
    _, meses = _fila_de_meses(filas)
    if meses and len(con_codigo) >= 10:
        iso = sum(1 for f in filas[:25] for c in f if re.match(r"^20\d{2}-\d{2}$", _t(c)))
        estados_armados = {"ESTADO DE RESULTADOS", "BALANCE GENERAL"} <= titulos     # ya es un estado financiero, no una balanza
        return "consolidado_financieros" if (iso >= 4 and "CODIGO" in planas) or estados_armados else "balanzas_por_mes"
    if len(con_codigo) >= 10:
        numericas = max((sum(1 for c in f if isinstance(numero(c), float) and _t(c) != "") for f in con_codigo[:40]), default=0)
        if numericas >= 4:
            return "balanza_mensual"
    return "desconocido"


def detectar(ruta):
    """[(hoja, formato)] para cada hoja con contenido. La primera hoja reconocida como crudo es la que se usa."""
    return [(n, _una_hoja(n, f)) for n, f in _hojas(ruta) if any(any(_t(c) for c in x) for x in f)]


def hoja_de_crudo(ruta, hoja=None):
    hallados = detectar(ruta)
    if hoja:
        hallados = [h for h in hallados if h[0] == hoja] or hallados
    listos = [h for h in hallados if FORMATOS[h[1]][1] == "listo" or h[1] == "modelo_eeff"]
    return (listos or hallados or [("", "desconocido")])[0]


# ------------------------------------------------------------------ balanzas con un mes por columna
def leer_por_mes(ruta, hoja=None):
    """Devuelve (cuentas, meses, notas). cuentas[codigo] = {'nombre', 'v': {mes: valor}}.
    Balance: saldo del mes como lo presenta el archivo (activo y pasivo en positivo). Resultados: movimiento
    del mes (ingreso en positivo, costo y gasto en negativo)."""
    return _por_mes(ruta, hoja)[:3]


def entre_empresas(ruta, hoja=None):
    """Saldos entre empresas que el archivo detalla al pie: {codigo: {'nombre', 'v': {mes: saldo}}}.
    Son subcuentas de cuentas que ya están en la balanza; sirven para eliminar al consolidar."""
    return _por_mes(ruta, hoja)[3]


def _entero(v):
    """El código como texto: 102.0 (así llega de Excel) es 102."""
    return str(int(v)) if isinstance(v, float) and v.is_integer() else re.sub(r"^(\d+)\.0$", r"\1", _t(v))


DE_RESULTADOS_EN_8 = re.compile(r"\bISR\b|\bPTU\b|IMPUESTO|PROVISION|PARTICIPACION")


def clase_por_mes(cod, nombre=""):
    """activo, pasivo, capital, resultados u orden. Como balanza.tipo_de, más dos costumbres de los clientes: el capital
    guardado en 000-03xx (el primer tramo no dice nada: manda el segundo) y el ISR y la PTU en cuentas 8xx."""
    primero = balanza.tramo_que_manda(balanza.segmentos(cod), con_ceros=True)
    tipo = balanza.tipo_de(primero)
    if tipo == "orden" and primero[0] == "8" and DE_RESULTADOS_EN_8.search(plano(nombre)):
        return "resultados"
    if tipo != "balance":
        return tipo
    return {"1": "activo", "2": "pasivo", "3": "capital"}[primero[0]]


def tipo_por_mes(cod, nombre=""):
    clase = clase_por_mes(cod, nombre)
    return "balance" if clase in ("activo", "pasivo", "capital") else clase


def _hojas_por_mes(cuentas):
    segs = {k: balanza.segmentos(k) for k in cuentas}
    por = {}
    for k, sg in segs.items():
        por.setdefault(sg[0], []).append(k)
    return [k for k in cuentas if not any(o != k and segs[o][:len(segs[k])] == segs[k] for o in por[segs[k][0]])]


def _limpiar_por_mes(cuentas, meses, notas):
    """Quita lo que haría contar dos veces: (1) el detalle que el analista dejó de apoyo bajo una cuenta de mayor del
    balance y que no suma lo que la mayor; (2) los renglones de título (200-00-000 = todo el pasivo)."""
    segs = {k: balanza.segmentos(k) for k in cuentas}
    igual = lambda a, b: sum(1 for m in meses if abs(a[m] - b[m]) < 1) >= 0.8 * len(meses)
    memo = []
    for k in list(cuentas):
        if k not in cuentas or tipo_por_mes(k, cuentas[k]["nombre"]) != "balance":
            continue
        debajo = [o for o in cuentas if o != k and segs[o][:len(segs[k])] == segs[k]]
        hojas = [o for o in debajo if not any(p != o and segs[p][:len(segs[o])] == segs[o] for p in debajo)]
        if hojas and not igual(cuentas[k]["v"], {m: sum(cuentas[o]["v"][m] for o in hojas) for m in meses}):
            memo += debajo
            for o in debajo:
                del cuentas[o]
    if memo:
        notas.append(f"{len(memo)} subcuentas de balance vienen de apoyo bajo su cuenta de mayor y no la completan: se toma la de mayor "
                     f"({', '.join(memo[:5])}{'…' if len(memo) > 5 else ''}).")
    titulos = []
    for k in list(cuentas):
        sg = segs[k]
        if len(sg) == 1 and len(sg[0]) == 3 and sg[0][1:] == "00":
            otras = [o for o in _hojas_por_mes(cuentas) if o != k and o[0] == k[0] and not segs[o][0] == sg[0]]
            if otras and igual(cuentas[k]["v"], {m: sum(cuentas[o]["v"][m] for o in otras) for m in meses}) \
                    and any(abs(cuentas[k]["v"][m]) >= 1 for m in meses):
                titulos.append(k)
                del cuentas[k]
    # el renglón "Capital" que ya suma el capital y el resultado del año (300-00-000 = 301 + 304 + 305 + lo que va del año)
    resultados = [o for o in _hojas_por_mes(cuentas) if tipo_por_mes(o, cuentas[o]["nombre"]) == "resultados"]
    del_ano = {mes: sum(cuentas[o]["v"][m] for o in resultados for m in meses[:i + 1] if m[:4] == mes[:4]) for i, mes in enumerate(meses)}
    for k in list(cuentas):
        sg = segs[k]
        if len(sg) == 1 and len(sg[0]) == 3 and sg[0][1:] == "00" and clase_por_mes(k, cuentas[k]["nombre"]) == "capital":
            otras = [o for o in _hojas_por_mes(cuentas) if o != k and clase_por_mes(o, cuentas[o]["nombre"]) == "capital"]
            base = {m: sum(cuentas[o]["v"][m] for o in otras) for m in meses}
            if len(otras) >= 2 and any(igual(cuentas[k]["v"], {m: base[m] + s * del_ano[m] for m in meses}) for s in (1, -1)):
                titulos.append(k)
                del cuentas[k]
    if titulos:
        notas.append(f"{len(titulos)} renglones son el total de su grupo y no se suman: {', '.join(titulos)}.")
    # una cuenta de mayor de resultados que trae más (o menos) que sus subcuentas: la diferencia es movimiento sin subcuenta
    propias = []
    for k in list(cuentas):
        if len(segs[k]) != 1 or tipo_por_mes(k, cuentas[k]["nombre"]) != "resultados":
            continue
        debajo = [o for o in cuentas if o != k and segs.get(o, ())[:1] == segs[k]]
        hojas = [o for o in debajo if not any(p != o and segs[p][:len(segs[o])] == segs[o] for p in debajo)]
        resto = {m: cuentas[k]["v"][m] - sum(cuentas[o]["v"][m] for o in hojas) for m in meses}
        if hojas and any(abs(v) >= 1 for v in resto.values()):
            cuentas[k + "-PROPIA"] = {"nombre": cuentas[k]["nombre"] + " (sin subcuenta)", "v": resto}
            propias.append(k)
    if propias:
        notas.append(f"{len(propias)} cuentas de mayor de resultados traen importe que no está en sus subcuentas; se agrega como renglón propio "
                     f"para llegar al total de la mayor ({', '.join(propias[:5])}{'…' if len(propias) > 5 else ''}).")


CONVENCIONES = {}


def convencion_por_mes(cuentas, meses):
    """Cómo dejó los signos quien armó la hoja. Devuelve {'pasivo' y 'capital': 'positivo' | 'negativo', 'resultados': 'ingreso+' |
    'deudor', 'periodo': 'mes' | 'acumulado', 'cuadran': n}. Se elige la combinación con la que más meses cumplen
    Activo = Pasivo + Capital + resultado acumulado del año; si empatan, la más común (pasivo positivo, ingreso
    positivo y gasto negativo, movimiento del mes)."""
    llave = (id(cuentas), tuple(meses))
    if llave in CONVENCIONES:
        return CONVENCIONES[llave]
    hojas = [(k, clase_por_mes(k, cuentas[k]["nombre"])) for k in _hojas_por_mes(cuentas)]
    tol = max(2, 0.05 * len(cuentas))
    mejor = None
    # sumas por clase y mes, una sola vez
    suma = {c: {m: 0.0 for m in meses} for c in ("activo", "pasivo", "capital", "resultados", "orden")}
    for k, clase in hojas:
        if clase in suma:
            for m in meses:
                suma[clase][m] += cuentas[k]["v"][m]
    del_ano = {mes: sum(suma["resultados"][m] for m in meses[:i + 1] if m[:4] == mes[:4]) for i, mes in enumerate(meses)}
    for pasivo in ("positivo", "negativo"):
        for capital in ("positivo", "negativo"):
            for resultados in ("ingreso+", "deudor"):
                for periodo in ("mes", "acumulado"):
                    bien = 0
                    for mes in meses:
                        r = suma["resultados"][mes] if periodo == "acumulado" else del_ano[mes]
                        d = suma["activo"][mes] + (1 if pasivo == "negativo" else -1) * suma["pasivo"][mes] \
                            + (1 if capital == "negativo" else -1) * suma["capital"][mes] + (r if resultados == "deudor" else -r)
                        o = suma["orden"][mes]           # las cuentas de orden a veces dejan un saldo suelto
                        bien += min(abs(d), abs(d + o), abs(d - o)) < tol
                    if mejor is None or bien > mejor["cuadran"]:
                        mejor = {"pasivo": pasivo, "capital": capital, "resultados": resultados, "periodo": periodo, "cuadran": bien,
                                 "resultado_en_capital": []}
    # ¿Nadie traspasó el resultado al capital al cerrar el año? Entonces el balance cuadra contra el resultado
    # acumulado desde el primer mes de la hoja, no contra el del año.
    mejor["sin_cierre"] = False
    if mejor["periodo"] == "mes" and len({m[:4] for m in meses}) > 1:
        corrido, total = {}, 0.0
        for m in meses:
            total += suma["resultados"][m]
            corrido[m] = total
        bien = 0
        for mes in meses:
            d = suma["activo"][mes] + (1 if mejor["pasivo"] == "negativo" else -1) * suma["pasivo"][mes] \
                + (1 if mejor["capital"] == "negativo" else -1) * suma["capital"][mes] \
                + (corrido[mes] if mejor["resultados"] == "deudor" else -corrido[mes])
            o = suma["orden"][mes]
            bien += min(abs(d), abs(d + o), abs(d - o)) < tol
        if bien > mejor["cuadran"]:
            mejor.update(cuadran=bien, sin_cierre=True)
    # ¿El capital ya trae adentro el resultado del año (una cuenta "Resultado del ejercicio" que se mueve cada mes)?
    # Entonces el balance cuadra solo y esa cuenta repite lo que ya dicen las de resultados.
    for pasivo in ("positivo", "negativo"):
        for capital in ("positivo", "negativo"):
            solo = sum(1 for mes in meses if abs(suma["activo"][mes] + (1 if pasivo == "negativo" else -1) * suma["pasivo"][mes]
                                                + (1 if capital == "negativo" else -1) * suma["capital"][mes]) < tol)
            if solo > mejor["cuadran"] and any(abs(del_ano[m]) >= 1 for m in meses):
                for resultados, periodo in (("ingreso+", "mes"), ("deudor", "mes"), ("ingreso+", "acumulado"), ("deudor", "acumulado")):
                    r = {m: suma["resultados"][m] if periodo == "acumulado" else del_ano[m] for m in meses}
                    s_r = (1 if resultados == "deudor" else -1) * (-1 if capital == "negativo" else 1) * -1
                    es = [k for k, clase in hojas if clase == "capital"
                          and sum(1 for m in meses if abs(cuentas[k]["v"][m] - s_r * r[m]) < tol) >= 0.8 * len(meses)]
                    if es:
                        mejor = {"pasivo": pasivo, "capital": capital, "resultados": resultados, "periodo": periodo, "cuadran": solo,
                                 "resultado_en_capital": es, "sin_cierre": False}
                        break
    CONVENCIONES[llave] = mejor
    return mejor


def _por_mes(ruta, hoja=None):
    nombre, filas = next((h for h in _hojas(ruta, max_filas=10 ** 6) if not hoja or h[0] == hoja), (None, None))
    if filas is None:
        raise ValueError(f"El archivo no tiene la hoja '{hoja}'.")
    i_enc, cols = _fila_de_meses(filas)
    if not cols:
        raise ValueError("No encontré la fila que rotula los meses.")
    cuentas, notas, aparte, detalle, ya_resultados, balance_antes, repetidas = {}, [], [], {}, False, False, []
    # Los financieros suelen dejar el balance a nivel de mayor (101, 102…) y los resultados a detalle (601-01-000):
    # un código de 3 o 4 dígitos sin separador también cuenta, si está en la columna donde vienen los códigos.
    import collections
    antes = min(min(cols.values()), 5)           # los códigos van antes de la primera columna de mes: 874.55 es un importe
    donde = collections.Counter(next(k for k, c in enumerate(f[:antes]) if CODIGO.match(_t(c)))
                                for f in filas[i_enc + 1:] if any(CODIGO.match(_t(c)) for c in f[:antes]))
    i_cod = donde.most_common(1)[0][0] if donde else None
    if i_cod is None:
        for k in range(min(4, min(cols.values()))):
            if sum(1 for f in filas[i_enc + 1:] if len(f) > k and CODIGO_SIMPLE.match(_entero(f[k]))) >= 20:
                i_cod = k
                break
    col_otro = _columnas_otro_catalogo(filas[i_enc + 1:], max(cols.values()))
    otro = {}
    for f in filas[i_enc + 1:]:
        j = next((k for k, c in enumerate(f[:antes]) if CODIGO.match(_t(c))), None)
        if j is None and i_cod is not None and len(f) > i_cod and CODIGO_SIMPLE.match(_entero(f[i_cod])) \
                and any(_t(c) and numero(c) is None for k, c in enumerate(f[:min(cols.values())]) if k != i_cod):
            j = i_cod                                    # cuenta de mayor: 102, 105, 201…
        if col_otro and len(f) > col_otro[2] and CODIGO_SAT.match(_t(f[col_otro[0]])):
            cod_nuevo = _t(f[col_otro[0]])
            otro.setdefault(cod_nuevo, {"nombre": re.sub(r"^\d{3}\s+", "", _t(f[col_otro[1]])), "valor": numero(f[col_otro[2]]) or 0.0,
                                        "renglon_de": _t(f[j]) if j is not None else None})
        if j is None:
            continue
        cod = _entero(f[j])
        primera = min(cols.values())
        es_nombre = lambda c: bool(_t(c)) and numero(c) is None and not CODIGO.match(_t(c))
        nombre = next((_t(f[k]) for k in list(range(j + 1, primera)) + list(range(j - 1, -1, -1)) if es_nombre(f[k])), "")   # primero lo que sigue al código
        es_balance = tipo_por_mes(cod, nombre) == "balance"
        if not es_balance and not ya_resultados:
            balance_antes = bool(cuentas)                # el archivo abre con el balance y después trae resultados
        ya_resultados = ya_resultados or not es_balance
        valores = {m: (numero(f[c]) or 0.0) if c < len(f) else 0.0 for m, c in cols.items()}
        if cod in cuentas and not (es_balance and ya_resultados and balance_antes):
            repetidas.append((cod, valores))            # la misma cuenta en otro renglón: abajo se ve si suma o si repite
            continue
        if cod in cuentas or (es_balance and ya_resultados and balance_antes):
            aparte.append(f"{cod} {nombre}")            # detalle de saldos entre empresas, al pie del archivo
            detalle.setdefault(cod, {"nombre": nombre,
                                     "v": {m: (numero(f[c]) or 0.0) if c < len(f) else 0.0 for m, c in cols.items()}})
            continue
        cuentas[cod] = {"nombre": nombre, "v": {m: (numero(f[c]) or 0.0) if c < len(f) else 0.0 for m, c in cols.items()}}
    meses = sorted(cols)
    if len(cuentas) < 5:
        raise ValueError("La hoja rotula meses, pero no trae un catálogo de cuentas: no es una balanza por mes.")
    _limpiar_por_mes(cuentas, meses, notas)
    if repetidas:
        # dos renglones con la misma cuenta: o son dos conceptos que se suman, o el segundo repite al primero.
        # Se queda lo que hace cuadrar más meses.
        import copy
        sumadas = copy.deepcopy(cuentas)
        for cod, valores in repetidas:
            if cod in sumadas:
                for m, v in valores.items():
                    sumadas[cod]["v"][m] += v
        codigos = sorted({cod for cod, _ in repetidas})
        if convencion_por_mes(sumadas, meses)["cuadran"] > convencion_por_mes(cuentas, meses)["cuadran"]:
            cuentas = sumadas
            notas.append(f"{len(codigos)} cuentas vienen en dos renglones y se sumaron ({', '.join(codigos[:5])}{'…' if len(codigos) > 5 else ''}).")
        else:
            notas.append(f"{len(codigos)} cuentas vienen repetidas en otro renglón: se toma el primero ({', '.join(codigos[:5])}{'…' if len(codigos) > 5 else ''}).")
    # una última columna que en realidad es el total del periodo (suma de las demás) no es un mes
    ultimo, resultados = meses[-1], [c for k, c in cuentas.items() if tipo_por_mes(k, c["nombre"]) != "balance"]
    con_dato = [c for c in resultados if abs(c["v"][ultimo]) >= 1]
    es_total = [c for c in con_dato if abs(c["v"][ultimo] - sum(c["v"][m] for m in meses[:-1])) < 2]
    if len(con_dato) >= 5 and len(es_total) >= 0.8 * len(con_dato):
        notas.append(f"La columna rotulada {ultimo} trae el total acumulado de cada cuenta, no el mes: se ignora.")
        meses = meses[:-1]
    vacios = [m for m in meses if not any(abs(c["v"][m]) >= 1 for c in cuentas.values())]
    if vacios:
        notas.append(f"Meses sin datos: {', '.join(vacios)}.")
        meses = [m for m in meses if m not in vacios]
    if not meses:
        raise ValueError("Ningún mes de la hoja trae datos.")
    if aparte:
        notas.append(f"{len(aparte)} renglones de saldos entre empresas al pie del archivo: no se suman a la balanza "
                     f"({'; '.join(aparte[:4])}{'…' if len(aparte) > 4 else ''}).")
    cambio = None
    if otro:
        # el bloque no dice de qué mes es: es el mes que sigue al último del catálogo anterior
        a_, m_ = int(meses[-1][:4]), int(meses[-1][5:])
        mes_otro = f"{a_ + (m_ == 12)}-{m_ % 12 + 1:02d}"
        cambio = {"mes": mes_otro, "cuentas": otro}
        notas.append(f"Cambio de catálogo: {mes_otro} viene aparte, con {len(otro)} cuentas en otro catálogo "
                     f"({', '.join(list(otro)[:3])}…). Para armarlo hacen falta las equivalencias entre catálogos (catalogos.py).")
    return cuentas, meses, notas, detalle, cambio


def cambio_de_catalogo(ruta, hoja=None):
    """Si el archivo trae un mes en otro catálogo: {'mes', 'cuentas': {codigo: {'nombre', 'valor', 'renglon_de'}}}. Si no, None.
    'renglon_de' es la cuenta del catálogo anterior que está en el mismo renglón del archivo."""
    return _por_mes(ruta, hoja)[4]


def _columnas_otro_catalogo(filas, ultima_de_meses):
    """(columna de código, de nombre, de valor) de un segundo catálogo puesto a la derecha de los meses, o None."""
    ancho = max((len(f) for f in filas), default=0)
    for c in range(ultima_de_meses + 1, ancho - 1):
        con = [f for f in filas if len(f) > c and CODIGO_SAT.match(_t(f[c]))]
        if len(con) < 10:
            continue
        for v in range(c + 2, ancho):
            if sum(1 for f in con if len(f) > v and _t(f[v]) and isinstance(numero(f[v]), float)) >= 0.8 * len(con):
                return c, c + 1, v
    return None


def con_mes_del_otro_catalogo(cuentas, meses, cambio, equivalencias):
    """Pasa el mes del catálogo nuevo a las cuentas del anterior, según las equivalencias, para que el mes
    siga a los demás (saldos iniciales, acumulados y el mapa del cliente). Lo que no tiene equivalencia entra
    como cuenta nueva con su propio código. Devuelve (cuentas, meses)."""
    mes = cambio["mes"]
    cuentas = {k: {"nombre": c["nombre"], "v": {**c["v"], mes: 0.0}} for k, c in cuentas.items()}
    for nuevo, c in cambio["cuentas"].items():
        viejo = (equivalencias.get(nuevo) or {}).get("anterior")
        if viejo in cuentas:
            cuentas[viejo]["v"][mes] += c["valor"]
        else:
            cuentas[nuevo] = {"nombre": c["nombre"], "v": {**{m: 0.0 for m in meses}, mes: c["valor"]}}
    return cuentas, meses + [mes]


def balanza_de_por_mes(cuentas, meses, mes, notas=None):
    """Filas de balanza del mes, saldos con signo deudor. El archivo no trae cargos y abonos: se pone el neto."""
    if mes not in meses:
        raise ValueError(f"El archivo no trae {mes}. Trae de {meses[0]} a {meses[-1]}.")
    anterior = meses[meses.index(mes) - 1] if meses.index(mes) > 0 else None
    conv = convencion_por_mes(cuentas, meses)
    if notas is not None and (conv["pasivo"], conv["capital"], conv["resultados"], conv["periodo"]) != ("positivo", "positivo", "ingreso+", "mes"):
        notas.append("Signos de la hoja: pasivo en " + conv["pasivo"] + ", capital en " + conv["capital"] + ", resultados "
                     + ("con signo deudor" if conv["resultados"] == "deudor" else "con el ingreso en positivo")
                     + (", acumulados en el año." if conv["periodo"] == "acumulado" else ", del mes."))
    s_pas = 1 if conv["pasivo"] == "negativo" else -1
    s_cap = 1 if conv["capital"] == "negativo" else -1
    s_res = 1 if conv["resultados"] == "deudor" else -1
    del_ano = [m for m in meses if m[:4] == mes[:4] and m < mes]
    if notas is not None and conv["resultado_en_capital"]:
        notas.append(f"{', '.join(conv['resultado_en_capital'])} trae el resultado del año dentro del capital: no se suma, porque ya está en las cuentas de resultados.")
    filas = []
    for cod in sorted(cuentas):
        if cod in conv["resultado_en_capital"]:
            continue
        c = cuentas[cod]
        clase = clase_por_mes(cod, c["nombre"])
        if clase in ("activo", "pasivo", "capital"):
            signo = 1 if clase == "activo" else s_pas if clase == "pasivo" else s_cap
            sf = signo * c["v"][mes]
            si = signo * c["v"][anterior] if anterior else 0.0     # del primer mes no se conoce el saldo previo: todo cuenta como movimiento
        elif conv["periodo"] == "acumulado" and clase == "resultados":
            si = s_res * c["v"][del_ano[-1]] if del_ano else 0.0
            sf = s_res * c["v"][mes]
        else:
            si = s_res * sum(c["v"][m] for m in del_ano)
            sf = si + s_res * c["v"][mes]                           # resultado del mes: con el ingreso en positivo, deudor = -valor
        filas.append([cod, c["nombre"], si, sf])
    # Cierre del ejercicio: de diciembre a enero el resultado del año pasa a capital con una póliza que este
    # archivo no trae. Se reconoce porque el descuadre de enero es justo el resultado del año anterior.
    capital = [f for f in filas if clase_por_mes(f[0], f[1]) == "capital"]
    de_resultados = [k for k in _hojas_por_mes(cuentas) if clase_por_mes(k, cuentas[k]["nombre"]) == "resultados"]   # sin las de mayor: no contar dos veces
    if conv["sin_cierre"] and capital:
        # el resultado de los años anteriores sigue fuera del capital: se le suma a resultados de ejercicios anteriores
        previos = s_res * sum(cuentas[k]["v"][m] for k in de_resultados for m in meses if m[:4] < mes[:4])
        if abs(previos) >= 1:
            f = next((f for f in capital if "EJERCICIOS ANTERIORES" in plano(f[1])), capital[0])
            f[2] += previos
            f[3] += previos
            if notas is not None:
                notas.append(f"La hoja no traspasa el resultado al capital al cerrar el año: el de años anteriores ({-previos:,.0f}) "
                             f"se suma a {f[0]} {f[1]}.")
    elif anterior and anterior[:4] != mes[:4]:
        descuadre = sum(f[3] - f[2] for f in filas)
        previo = s_res * sum((cuentas[k]["v"][anterior] if conv["periodo"] == "acumulado" else sum(cuentas[k]["v"][m] for m in meses if m[:4] == anterior[:4]))
                             for k in de_resultados)
        if abs(descuadre) >= 1 and abs(descuadre - previo) <= max(10, len(cuentas)) and capital:
            f = max(capital, key=lambda f: abs(f[3] - f[2]))
            f[2] += descuadre
            if notas is not None:
                notas.append(f"Cierre de {anterior[:4]}: el resultado del año ({-previo:,.0f}) pasó a {f[0]} {f[1]}; "
                             f"se toma como saldo inicial de {mes}, no como movimiento del mes.")
    salida = {cod: [cod, nombre, si, max(sf - si, 0), max(si - sf, 0), sf] for cod, nombre, si, sf in filas}
    # las cuentas de mayor se rehacen como la suma de sus cuentas de último nivel, para que cargos y abonos también sumen
    segs = {cod: balanza.segmentos(cod) for cod in salida}
    hojas = set(_hojas_por_mes(salida))
    for cod in salida:
        if cod not in hojas:
            suyas = [salida[o] for o in hojas if segs[o][:len(segs[cod])] == segs[cod]]
            salida[cod][2:] = [sum(f[i] for f in suyas) for i in (2, 3, 4, 5)]
    return [[f[0], f[1]] + [round(v, 2) for v in f[2:]] for f in salida.values()]


# ------------------------------------------------------------------ cualquier crudo -> balanza de un mes
def _saldos_de_hojas_previas(ruta, hoja_actual, primer_mes, ya_estan):
    """Saldo con que cierran, en las hojas de periodos anteriores del mismo libro de Odoo, las cuentas de balance que la
    hoja actual no trae. De cada cuenta vale la hoja más reciente donde aparece. Devuelve ({codigo: (nombre, saldo)}, hojas)."""
    import mayor
    previas = []
    for nombre_hoja, formato in detectar(ruta):
        if formato != "mayor_odoo" or nombre_hoja == hoja_actual:
            continue
        try:
            nombres, mov, _, del_libro, _ = mayor.leer_mayor(ruta, nombre_hoja, con_saldos=True)
        except ValueError:
            continue
        meses = sorted({m for c in mov.values() for m in c})
        if meses and meses[-1] < primer_mes:
            previas.append((meses[-1], nombre_hoja, nombres, mov, del_libro))
    arrastre, usadas = {}, []
    for _, nombre_hoja, nombres, mov, del_libro in sorted(previas, key=lambda p: p[0], reverse=True):
        for k in nombres:
            if k in ya_estan or k in arrastre or balanza.tipo_de(balanza.tramo_que_manda(balanza.segmentos(k))[0]) != "balance":
                continue
            saldo = round(del_libro.get(k, 0.0) + sum(d - h for d, h in mov.get(k, {}).values()), 2)
            arrastre[k] = (nombres[k], saldo)
            if abs(saldo) >= 0.005 and nombre_hoja not in usadas:
                usadas.append(nombre_hoja)
    return {k: v for k, v in arrastre.items() if abs(v[1]) >= 0.005}, usadas


def a_balanza(ruta, mes=None, saldos=None, hoja=None, equivalencias=None):
    """Devuelve (ruta de una balanza del mes, formato, notas). Si el archivo ya es una balanza, es el mismo archivo.
    equivalencias: archivo de catalogos.py, para el mes que llegó en otro catálogo."""
    from mayor import ENCABEZADO
    nombre = "hoja" if isinstance(ruta, list) else os.path.splitext(os.path.basename(ruta))[0]
    de_hoja, ruta_original = None, ruta
    if not isinstance(ruta, list) and str(ruta).lower().endswith(".xls"):
        # un .xls viejo: se abre el libro completo y se trabaja con las filas de la hoja pedida (o la primera reconocida)
        import censo
        hojas = [(n, f) for n, f in censo.libro(ruta) if any(any(_t(c) for c in x) for x in f)]
        if hoja:
            hojas = [h for h in hojas if h[0] == hoja] or hojas
        listas = [h for h in hojas if FORMATOS[_una_hoja(h[0], h[1][:400])][1] == "listo"]
        if listas or hojas:
            de_hoja, ruta = (listas or hojas)[0]
            hoja = None
    hoja_usada, formato = hoja_de_crudo(ruta, hoja)
    if formato in ("mayor_contpaqi", "auxiliar_contpaqi", "auxiliar_coi") and hoja_usada and not isinstance(ruta, list) \
            and str(ruta).lower().endswith((".xlsx", ".xlsm")):
        # estos lectores abren la hoja activa del libro: si el reporte está en otra, se les pasan sus filas
        import openpyxl
        ws = openpyxl.load_workbook(ruta, data_only=True, read_only=True)[hoja_usada]
        ws.reset_dimensions()
        de_hoja, ruta, hoja_usada = hoja_usada, [list(f) for f in ws.iter_rows(values_only=True)], ""
    descripcion, estado = FORMATOS[formato]
    notas = [f"Formato reconocido: {descripcion}" + (f" (hoja {de_hoja or hoja_usada})" if de_hoja or hoja_usada else "") + "."]
    if formato == "balanza_mensual":
        return ruta, formato, notas
    if formato in ("mayor_odoo", "balanzas_por_mes", "modelo_eeff", "base_plana", "mayor_contpaqi", "auxiliar_contpaqi", "auxiliar_coi", "estados_por_mes"):
        plana = formato == "base_plana"
        if formato == "estados_por_mes":
            # el cliente no manda balanza: manda el Balance general y el Estado de resultados que imprime su sistema.
            # Vienen en hojas o archivos distintos; se juntan los dos y de ahí sale la balanza del mes
            import estados_mes
            if isinstance(ruta_original, list):
                raise ValueError("Para leer estados por mes necesito el archivo, no una hoja suelta.")
            import estados_codigo
            con_codigo = bool(estados_codigo._de_un_archivo(ruta_original))    # los estados traen el código de cada cuenta
            if con_codigo:
                cuentas, meses, extra, _ = estados_codigo.juntar(ruta_original)
            else:
                cuentas, meses, extra = estados_mes.juntar(ruta_original)
            notas += extra
        elif formato in ("mayor_contpaqi", "auxiliar_contpaqi", "auxiliar_coi"):
            import contpaqi, auxiliar_coi
            cuentas, info = (auxiliar_coi if formato == "auxiliar_coi" else contpaqi).leer(ruta)
            meses = info["meses"]
            notas.append((f"{info['empresa']}, del {info['periodo']}: " if info["empresa"] else "") + f"{len(cuentas)} cuentas, "
                         f"{sum(c['movimientos'] for c in cuentas.values()):,} movimientos. Trae saldos iniciales.")
            notas += [f"OJO {n}: {d}" for n, ok, d in contpaqi.revisar(cuentas, info) if not ok] + info["avisos"]
        elif formato == "mayor_odoo":
            import mayor
            nombres, mov, lineas, del_libro, totales = mayor.leer_mayor(ruta, hoja_usada or None, con_saldos=True)
            meses = sorted({m for c in mov.values() for m in c})
            notas.append(f"{len(nombres)} cuentas, {lineas:,} movimientos, de {meses[0]} a {meses[-1]}.")
            malas = [k for k in totales if abs(del_libro.get(k, 0.0) + sum(d - h for d, h in mov[k].values()) - totales[k]) > 0.05]
            if malas:
                notas.append(f"OJO {len(malas)} cuentas no llegan al total que da el libro: {', '.join(malas[:6])}")
            if not saldos and not isinstance(ruta, list) and str(ruta).lower().endswith((".xlsx", ".xlsm")):
                # Odoo solo lista las cuentas que se movieron en el periodo. Las que traen saldo y no se movieron este año
                # (un activo fijo, el capital) se buscan en las hojas de años anteriores del mismo libro
                # y si esta hoja no trae ningún saldo inicial (el libro arranca de cero en enero), el de todas las cuentas
                # de balance es el cierre de la hoja del año anterior
                sin_ninguno = not del_libro
                arrastre, de_donde = _saldos_de_hojas_previas(ruta, hoja_usada, meses[0], set() if sin_ninguno else set(nombres))
                if arrastre:
                    for k, (nombre_k, saldo_k) in arrastre.items():
                        del_libro[k] = saldo_k
                        nombres.setdefault(k, nombre_k)
                        mov.setdefault(k, {})
                    notas.append((f"La hoja no trae saldos iniciales: los de {len(arrastre)} cuentas de balance se tomaron del cierre de las hojas "
                                  if sin_ninguno else
                                  f"{len(arrastre)} cuentas con saldo que no se movieron en este periodo se tomaron de las hojas ")
                                 + f"anteriores del libro ({', '.join(de_donde)}).")
            if del_libro and not saldos:
                notas.append(f"Trae el balance inicial de {len(del_libro)} cuentas.")
                falta = -sum(del_libro.values())
                if abs(falta) > 1:           # Odoo solo lista las cuentas que se movieron en el periodo
                    notas.append(f"OJO los balances iniciales del libro no suman cero: faltan {falta:,.2f}. El libro de Odoo no trae las "
                                 f"cuentas que no se movieron en el periodo aunque tengan saldo; hace falta la balanza del arranque (--saldos) "
                                 f"para completar el Balance.")
            if not saldos and not del_libro:
                notas.append("El mayor no trae saldos iniciales: el Estado de Resultados sale bien, el Balance no. Usa --saldos.")
        elif formato == "balanzas_por_mes":
            cuentas, meses, extra, _, cambio = _por_mes(ruta, hoja_usada or None)
            notas += [f"{len(cuentas)} cuentas, de {meses[0]} a {meses[-1]}."] + extra
            if cambio and equivalencias and mes == cambio["mes"]:
                import json
                with open(equivalencias, encoding="utf-8") as f:
                    eq = json.load(f)
                import catalogos
                ok, texto, _ = catalogos.cuadre(cuentas, meses, cambio)
                if not ok:
                    raise ValueError("\n".join(notas[:-1] + [
                        f"{mes} llegó en otro catálogo y así como viene no cuadra. {texto}.",
                        "No armo ese mes con una balanza descuadrada. Para ver de dónde puede venir: python3 catalogos.py " + ruta]))
                cuentas, meses = con_mes_del_otro_catalogo(cuentas, meses, cambio, eq["equivalencias"])
                sin = sum(1 for k in cambio["cuentas"] if not (eq["equivalencias"].get(k) or {}).get("anterior"))
                notas[-1] = (f"Cambio de catálogo: {cambio['mes']} se pasó al catálogo anterior con {equivalencias} "
                             f"({len(cambio['cuentas']) - sin} cuentas con equivalencia, {sin} entran como cuentas nuevas"
                             + ("; equivalencias sin aprobar" if eq.get("estado") != "aprobado" else "") + ").")
            elif cambio and mes == cambio["mes"]:
                raise ValueError("\n".join(notas))
        else:
            if not plana:
                import modelo_eeff
                try:
                    bd, catalogo = modelo_eeff.leer(ruta)
                    meses = modelo_eeff.meses(bd)
                    notas += [f"Meses {meses[0]} a {meses[-1]}."] + modelo_eeff.especiales(bd)
                except ValueError as e:
                    plana = True
                    notas.append(f"La hoja no sigue al pie el formato del skill ({e}) Se lee como base de movimientos.")
            if plana:
                import base_plana, mayor
                nombres, mov, del_libro, info_bp = base_plana.leer(ruta, hoja_usada or None)
                meses = info_bp["meses"]
                notas.append(f"{len(nombres)} cuentas, {info_bp['lineas']:,} movimientos, de {meses[0]} a {meses[-1]}.")
                if not saldos:
                    notas += [f"OJO {n}: {d}" for n, ok, d in base_plana.revisar(mov, del_libro, info_bp) if not ok] + info_bp["avisos"]
        if not mes:
            raise ValueError("\n".join(notas + [f"Este archivo trae varios meses: indica cuál con --mes AAAA-MM (de {meses[0]} a {meses[-1]})."]))
        if mes not in meses:
            raise ValueError(f"El archivo no trae {mes}. Trae de {meses[0]} a {meses[-1]}.")
        if formato in ("mayor_contpaqi", "auxiliar_contpaqi", "auxiliar_coi"):
            filas = contpaqi.balanza_del_mes(cuentas, mes)
        elif formato == "mayor_odoo":
            s, ns = mayor.leer_saldos(saldos) if saldos else (del_libro, {})
            filas = mayor.balanza_del_mes(nombres, mov, mes, s, ns)
        elif formato == "estados_por_mes" and con_codigo:
            filas = estados_codigo.balanza_del_mes(cuentas, meses, mes)
        elif formato in ("balanzas_por_mes", "estados_por_mes"):
            filas = balanza_de_por_mes(cuentas, meses, mes, notas)
        elif plana:
            s, ns = mayor.leer_saldos(saldos) if saldos else (del_libro, {})
            filas = base_plana.balanza_del_mes(nombres, mov, mes, s, ns)
        else:
            filas = modelo_eeff.balanza_del_mes(bd, catalogo, mes)
        destino = os.path.join(tempfile.gettempdir(), f"balanza_{nombre}_{mes}.csv")
        with open(destino, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([ENCABEZADO + (["Con signo"] if formato in ("mayor_odoo", "base_plana") or (formato == "estados_por_mes" and con_codigo) else [])] + filas)
        return destino, formato, notas
    raise ValueError("\n".join(notas + [f"Estado: {estado}."] + (
        ["Para darlo de alta necesito este archivo de ejemplo y, si existe, el modelo que armaron con él."] if formato == "desconocido" else [])))


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    ruta = sys.argv[1]
    if not os.path.exists(ruta):
        sys.exit(f"No encuentro el archivo: {ruta}")
    for hoja, formato in detectar(ruta):
        descripcion, estado = FORMATOS[formato]
        print(f"{('Hoja ' + hoja + ': ') if hoja else ''}{descripcion}\n   lector: {estado}")
    try:
        _, _, notas = a_balanza(ruta)
        for n in notas[1:]:
            print(f"   {n}")
    except ValueError as e:
        for linea in str(e).split("\n")[1:]:
            print(f"   {linea}")


if __name__ == "__main__":
    main()
