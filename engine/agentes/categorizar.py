"""Alta de un cliente en la ruta Financiero: la IA propone el mapa de cuentas.

El código arma el Input y propone lo fijo por reglas (balanza.py, estados.py,
proponer.py). Aquí la IA hace lo que es criterio: define las categorías de
Ingreso, Costo y Gasto de la empresa (máximo 5 por bloque), asigna cada cuenta
a una categoría y a un concepto, y revisa las categorías del Balance. Después
el código valida todo. El mapa sale como PROPUESTO: lo aprueba una persona.

  # guardar un modelo ya hecho por un analista como ejemplo para la IA
  python3 categorizar.py ejemplo datos/Wu_Input.csv --cliente "Wu" --giro "alimentos de consumo, venta en línea y en tiendas"

  # proponer el mapa de un cliente nuevo (y, si existe su modelo, medir contra él)
  python3 categorizar.py proponer datos/balanza.csv --cliente "X" --giro "..." --salida mapas/x_propuesto.json
        [--nivel-balance 1|hoja] [--comparar Input.csv --mes 2026-10]

Necesita PROVEEDOR y ANTHROPIC_API_KEY (source entorno.sh). Modelo: MODELO_MAPA.
"""
import argparse, asyncio, glob, json, logging, os, re, sys
import balanza, estados, modelo_input
from balanza import plano
from proponer import POR_DEFINIR

log = logging.getLogger("categorizar")
MODELO = os.getenv("MODELO_MAPA") or os.getenv("MODELO") or "claude-sonnet-5-5"
MAX_CATEGORIAS = 5
ER_LIBRES = ["Ingreso", "Costo", "Gasto"]
OTRAS = ["Depreciación y amortización", "Gasto financiero", "Fluctuación Cambiaria", "Otros Ingresos/Gastos", "Impuestos"]
ACTIVO = ["Caja Chica", "Bancos", "Inversiones Temporales", "Clientes", "Cuentas por Cobrar", "Impuestos por Cobrar",
          "Inventario", "Pagos Anticipados", "Activo Fijo", "Depreciación Acumulada", "Activo Intangible",
          "Amortización Acumulada", "Otros Activos LP"]
PASIVO = ["Proveedores", "Cuentas por Pagar", "Deuda Corto Plazo", "Impuestos por Pagar", "Cobros Anticipados",
          "Deuda Largo Plazo", "Otros Pasivos LP", "Capital de Accionistas", "Utilidades Retenidas"]
FIJAS = {"Otras Cuentas": OTRAS, "Activo": ACTIVO, "Pasivo y Capital": PASIVO}

SISTEMA = f"""Eres analista financiero de Monthly, un CFO con IA para empresas mexicanas. Das de alta a un cliente nuevo: recibes las cuentas de su contabilidad y decides en qué categoría del modelo financiero de Monthly va cada una. Un analista humano revisará y aprobará tu propuesta.

CÓMO ES EL MODELO
- Estado de Resultados en cuatro bloques: Ingreso, Costo, Gasto y Otras Cuentas. EBITDA = Ingreso + Costo + Gasto. Lo que va en Otras Cuentas queda debajo del EBITDA.
- Ingreso, Costo y Gasto: TÚ defines las categorías de esta empresa, máximo {MAX_CATEGORIAS} por bloque. Cada categoría ocupa una casilla numerada (segmento 1 a {MAX_CATEGORIAS}).
- Otras Cuentas usa categorías fijas: {", ".join(OTRAS)}.
- Balance usa categorías fijas. Activo: {", ".join(ACTIVO)}. Pasivo y Capital: {", ".join(PASIVO)}.
- Cada cuenta de Ingreso, Costo y Gasto lleva además un concepto: el renglón de detalle dentro de su categoría. Varias cuentas parecidas comparten concepto. Máximo {estados.MAX_CONCEPTOS} conceptos distintos por categoría.

REGLA PRINCIPAL: APÉGATE A LO QUE HACEN LOS ANALISTAS DE MONTHLY
- Recibes modelos de otros clientes hechos por analistas, y en cada cuenta sus "precedentes": cómo clasificaron ellos esa misma cuenta (mismo código o mismo nombre) en otros clientes. Tu trabajo es reproducir su criterio, no mejorarlo.
- Si una cuenta tiene precedente, sigue su SECCIÓN tal cual. No muevas cuentas entre Ingreso, Costo, Gasto y Otras Cuentas por criterio propio, aunque te parezca más correcto contablemente.
- Excepción: un precedente que solo coincide por un nombre genérico (Sueldos y salarios, Cuotas IMSS, Mantenimiento, Rentas) viene de otro cliente con otro catálogo. Si el catálogo de ESTE cliente separa los bloques (por ejemplo 61xx producción y 62xx administración y ventas), manda la estructura del catálogo: la nómina, cuotas y mantenimiento que están dentro del bloque de producción van a Costo. Anótalo en notas.
- Si los precedentes de una cuenta se contradicen entre clientes, sigue al cliente más parecido a este (mismo catálogo de cuentas y giro parecido) y anótalo en notas.
- Si una cuenta no tiene precedente, la sugerencia de las reglas es solo una pista. Cuando dice «por el nombre de su mayor» casi siempre acierta; cuando dice «solo por el primer dígito», decide tú la sección por lo que es la cuenta. Busca en los ejemplos la cuenta más parecida para decidir la categoría.
- Costo es lo que la empresa consume para producir o entregar lo que vende: materia prima, materiales, partes y refacciones de fabricación, mano de obra del personal de planta con sus prestaciones y cuotas (IMSS, INFONAVIT, SAR), mantenimiento, energía y servicios de la planta, maquila y fletes de lo vendido. Gasto es lo de administración y ventas. Mira cómo está armado el catálogo del cliente: si un bloque de cuentas es de producción (materiales de fabricación, gastos de fabricación, sueldos de planta), el bloque completo va a Costo.
- Intereses ganados, ganancia o pérdida cambiaria, ganancia por actualización y otros productos financieros no son venta: van a Otras Cuentas aunque las reglas digan Ingreso.
- En Balance y Otras Cuentas, igual: usa la categoría del precedente; si no hay, la de las reglas.

CATEGORÍAS DE INGRESO, COSTO Y GASTO (máximo {MAX_CATEGORIAS} por bloque)
- Parte del juego de categorías del cliente ejemplo más parecido y úsalo con sus mismos nombres. Cambia, agrega o quita una categoría solo si este negocio tiene algo que ese juego no cubre, y dilo en notas.
- No partas una categoría del analista en varias ni juntes varias en una por gusto: si el analista lleva todo el ingreso en una sola categoría, tú también.
- El juego del ejemplo es el punto de partida, no una camisa de fuerza. Si este cliente tiene un grupo de cuentas sin precedente que no cabe en ninguna categoría (por ejemplo, nómina de producción dentro del costo, que el ejemplo no tiene), crea una categoría para ese grupo en lugar de meterlo a la fuerza en otra.
- Nunca dejes una categoría sin cuentas: si una categoría del ejemplo no aplica a este cliente, quítala y usa esa casilla para lo que sí tiene.
- Conceptos: usa los mismos conceptos del precedente cuando existan.
- La sección y la categoría de una cuenta deben ser coherentes: si usas una categoría de Costo, la sección es Costo.
- Concepto: es un renglón de resumen, NO el nombre de cada cuenta. Nunca más de {estados.MAX_CONCEPTOS} conceptos distintos en una categoría.

REGLAS FIJAS DEL MODELO
- Depreciación y amortización del periodo SIEMPRE van en Otras Cuentas › Depreciación y amortización, aunque la cuenta esté dentro de gastos.
- En Balance elige solo de la lista fija.
- No decidas sobre cuentas de orden ni propongas limpiezas: si ves algo raro (saldo contrario a su naturaleza, cuenta a nombre de una persona, cuenta de orden con saldo), escríbelo en notas para el analista.
- Usa los códigos de cuenta tal como llegan. No inventes cuentas ni dejes ninguna sin responder.

CÓMO LEER LOS IMPORTES
- Estado de Resultados: movimiento del mes; los ingresos van en positivo y los costos y gastos en negativo. Un gasto en positivo o un ingreso en negativo es lo raro.
- Balance: saldo final. Activo, pasivo y capital van en positivo cuando el saldo es el normal de su lado. Negativo significa saldo contrario a su naturaleza, salvo depreciación y amortización acumuladas y estimaciones, que restan al activo y es normal que vayan en negativo.
- Los importes ya están revisados contra la balanza: no los recalcules ni comentes si cuadran.

NOTAS
- Máximo 8 notas, de una línea. Solo tres tipos: precedentes que se contradicen y a cuál seguiste, cuentas sin precedente donde tuviste que decidir, y cosas raras que ameritan revisión. No describas a dónde mandaste cada cuenta: eso ya va en la respuesta.

REGLAS FIJAS
- Depreciación y amortización del periodo SIEMPRE van en Otras Cuentas › Depreciación y amortización, aunque la cuenta esté dentro de gastos.
- Intereses y costo de créditos: Gasto financiero. Utilidad o pérdida cambiaria: Fluctuación Cambiaria. ISR y PTU: Impuestos. Comisiones bancarias y lo demás no operativo: Otros Ingresos/Gastos.
- En Balance elige solo de la lista fija. Préstamos y tarjetas: Deuda Corto Plazo o Deuda Largo Plazo. IVA, ISR, IEPS y retenciones: Impuestos por Cobrar o por Pagar. Depreciación acumulada y amortización acumulada tienen su propia categoría.
- No decidas sobre cuentas de orden ni propongas limpiezas: si ves algo raro (saldo contrario a su naturaleza, cuenta a nombre de una persona, cuenta de orden con saldo), escríbelo en notas para el analista.
- Usa los códigos de cuenta tal como llegan. No inventes cuentas ni dejes ninguna sin responder.

Responde llamando a la herramienta proponer_mapa una sola vez."""

HERRAMIENTA = {
    "name": "proponer_mapa",
    "description": "Entrega las categorías del cliente y la asignación de todas las cuentas.",
    "input_schema": {"type": "object", "properties": {
        "categorias": {"type": "array", "description": "Categorías que defines para Ingreso, Costo y Gasto", "items": {"type": "object", "properties": {
            "seccion": {"type": "string", "enum": ER_LIBRES},
            "segmento": {"type": "integer", "description": f"Casilla 1 a {MAX_CATEGORIAS} dentro del bloque"},
            "nombre": {"type": "string"},
            "que_incluye": {"type": "string", "description": "Una línea"}},
            "required": ["seccion", "segmento", "nombre", "que_incluye"]}},
        "cuentas": {"type": "array", "items": {"type": "object", "properties": {
            "codigo": {"type": "string"},
            "seccion": {"type": "string", "enum": ER_LIBRES + ["Otras Cuentas", "Activo", "Pasivo y Capital"]},
            "categoria": {"type": "string", "description": "Nombre exacto de una categoría tuya o de la lista fija"},
            "concepto": {"type": "string", "description": "Solo Ingreso, Costo y Gasto: renglón de detalle"}},
            "required": ["codigo", "seccion", "categoria"]}},
        "notas": {"type": "array", "items": {"type": "string"}, "description": "Decisiones de criterio y dudas para el analista, una por línea"}},
        "required": ["categorias", "cuentas", "notas"]},
}


# ------------------------------------------------------------------ ejemplos de otros clientes
def guardar_ejemplo(ruta_input, cliente, giro, carpeta="ejemplos"):
    """Convierte el Input de un modelo hecho por un analista en un ejemplo para la IA."""
    renglones = [r for r in modelo_input.leer(ruta_input) if r["nombre"] != "Utilidades acumuladas"]
    ejemplo = {"cliente": cliente, "giro": giro, "categorias": {}, "cuentas": []}
    for r in renglones:
        if r["seccion"] in ER_LIBRES:
            cats = ejemplo["categorias"].setdefault(r["seccion"], [])
            if r["categoria"] not in cats:
                cats.append(r["categoria"])
        ejemplo["cuentas"].append({k: r[k] for k in ("seccion", "codigo", "nombre", "categoria", "concepto")})
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, re.sub(r"[^a-z0-9]+", "_", plano(cliente).lower()).strip("_") + ".json")
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(ejemplo, f, ensure_ascii=False, indent=1)
    return ruta, ejemplo


def cargar_ejemplos(carpeta="ejemplos", excepto=""):
    """Todos los ejemplos menos el del propio cliente (para no medir contra su propia respuesta)."""
    ejemplos = []
    for ruta in sorted(glob.glob(os.path.join(carpeta, "*.json"))):
        with open(ruta, encoding="utf-8") as f:
            e = json.load(f)
        if plano(e["cliente"]) != plano(excepto):
            ejemplos.append(e)
    return ejemplos


def texto_ejemplo(e):
    lineas = [f"=== Ejemplo: {e['cliente']}" + (f" ({e['giro']})" if e.get("giro") else "")]
    for s in ER_LIBRES:
        lineas.append(f"Categorías de {s}: " + "; ".join(e["categorias"].get(s, [])))
    for c in e["cuentas"]:
        destino = f"{c['seccion']} › {c['categoria']}" + (f" › {c['concepto']}" if c.get("concepto") else "")
        lineas.append(f"{c.get('codigo') or '-'} {c['nombre']} -> {destino}")
    return "\n".join(lineas)


def indice_precedentes(ejemplos):
    """Cómo clasificaron los analistas cada cuenta en otros clientes: por código, por nombre y por grupo de balance."""
    por_codigo, por_nombre, por_grupo = {}, {}, {}
    for e in ejemplos:
        for c in e["cuentas"]:
            destino = (e["cliente"], c["seccion"], c["categoria"], c.get("concepto"))
            if c.get("codigo"):
                por_codigo.setdefault(c["codigo"], []).append(destino)
                if c["seccion"] in ("Activo", "Pasivo y Capital"):
                    por_grupo.setdefault(re.split(r"[.\-]", c["codigo"])[0], []).append(destino)
            por_nombre.setdefault(plano(re.sub(r"\s*\[\d+\]\s*$", "", c["nombre"])), []).append(destino)
    return por_codigo, por_nombre, por_grupo


def precedentes(cuenta, indice, seccion_reglas=None):
    """Lista de (cliente, sección, categoría, concepto), sin repetir cliente y destino.
    Por código vale todo. Por nombre solo vale dentro del mismo bloque: "Sueldos y salarios" existe
    en costo (mano de obra directa) y en gasto, y son cuentas distintas."""
    por_codigo, por_nombre, por_grupo = indice
    hallados = por_codigo.get(cuenta["codigo"])
    if not hallados:
        hallados = [p for p in por_nombre.get(plano(cuenta["nombre"]), [])
                    if cuenta["tipo"] == "balance" or seccion_reglas is None or p[1] in (seccion_reglas, "Otras Cuentas")]
    if not hallados and cuenta["tipo"] == "balance":
        hallados = por_grupo.get(cuenta["seg"][0], [])
    vistos, unicos = set(), []
    for cli, sec, cat, con in hallados:
        if (cli, sec, plano(cat)) not in vistos:
            vistos.add((cli, sec, plano(cat)))
            unicos.append((cli, sec, cat, con))
    return unicos


# ------------------------------------------------------------------ lo que ve la IA
def _cadena(c, por_codigo):
    """Códigos de las cuentas de las que cuelga c, de la mayor hacia abajo."""
    out, p = [], c["padre"]
    while p and p in por_codigo:
        out.insert(0, p)
        p = por_codigo[p]["padre"]
    return out


def texto_cuentas(cuentas, armado, ingreso_mes, indice=None):
    por_codigo = {c["codigo"]: c for c in cuentas}
    lineas = []
    for r in armado:
        if not r["codigo"]:
            continue
        c, ancestros = por_codigo[r["codigo"]], []
        p = c["padre"]
        while p:
            if por_codigo[p]["nombre"]:
                ancestros.insert(0, por_codigo[p]["nombre"])
            p = por_codigo[p]["padre"]
        sugerida = r["seccion"] + ("" if r["categoria"] == POR_DEFINIR else f" › {r['categoria']}")
        if r["seccion"] in estados.ER:
            import proponer
            mayor = plano(por_codigo[ancestros_cod[0]]["nombre"]) if (ancestros_cod := _cadena(c, por_codigo)) else plano(c["nombre"])
            por_nombre = any(re.search(patron, mayor) for patron, sec in proponer.SECCION_ER if sec)
            sugerida += " (por el nombre de su mayor)" if por_nombre else " (solo por el primer dígito del código)"
        pct = f" ({abs(r['valor']) / ingreso_mes:.1%} de la venta)" if ingreso_mes and r["seccion"] in estados.ER and abs(r["valor"]) >= 1 else ""
        lineas.append(f"{r['codigo']} | {r['nombre']} | dentro de: {' > '.join(ancestros) or '-'} | "
                      f"{'movimiento del mes' if r['seccion'] in estados.ER else 'saldo'}: {round(r['valor']) + 0:,}{pct} | reglas: {sugerida}"
                      + _texto_precedentes(c, indice, r["seccion"]))
    return "\n".join(lineas)


def _texto_precedentes(c, indice, seccion_reglas):
    if not indice:
        return ""
    p = precedentes(c, indice, seccion_reglas)
    if not p:
        return " | precedentes: ninguno"
    return " | precedentes: " + "; ".join(f"{cli}: {sec} › {cat}" + (f" › {con}" if con else "") for cli, sec, cat, con in p[:4])


def mensaje(cliente, giro, cuentas, armado, ejemplos, compacto=False):
    """compacto: sin los precedentes cuenta por cuenta (para el paso de definir categorías en clientes grandes,
    donde los precedentes van después, en cada parte)."""
    t = estados.totales(armado)
    orden = [c for c in cuentas if c["tipo"] == "orden" and c["hoja"] and abs(c["saldo_deudor"]) >= 1]
    partes = [f"CLIENTE NUEVO: {cliente}", f"Giro: {giro or 'no informado'}",
              "",
              "CUENTAS A CLASIFICAR (código | nombre | dentro de | importe | sugerencia de las reglas | precedentes de los analistas):",
              texto_cuentas(cuentas, armado, sum(r["valor"] for r in armado if r["seccion"] == "Ingreso" and r["valor"] > 0),
                            indice_precedentes(ejemplos) if ejemplos and not compacto else None)]
    if orden:
        partes += ["", "Cuentas de orden con saldo (no las clasifiques; solo coméntalas en notas):"] + \
                  [f"{c['codigo']} {c['nombre']}: {c['saldo_deudor']:,.0f}" for c in orden]
    if ejemplos:
        partes += ["", "MODELOS DE OTROS CLIENTES, HECHOS POR ANALISTAS DE MONTHLY:"] + \
                  [texto_ejemplo(e) for e in elegir_ejemplos(cuentas, ejemplos)]
    return "\n".join(partes)


MAX_EJEMPLOS_COMPLETOS = int(os.getenv("MAX_EJEMPLOS_COMPLETOS", "3"))


def elegir_ejemplos(cuentas, ejemplos, n=None):
    """Los modelos completos que se le enseñan a la IA: los n más parecidos a este cliente (mismas cuentas por código
    o por nombre). Los precedentes cuenta por cuenta salen de todos; el modelo completo solo de estos, para que el
    mensaje no crezca con cada cliente que se agrega a los ejemplos."""
    n = n or MAX_EJEMPLOS_COMPLETOS
    if len(ejemplos) <= n:
        return ejemplos
    codigos = {c["codigo"] for c in cuentas}
    nombres = {plano(c["nombre"]) for c in cuentas}
    def parecido(e):
        return sum(1 for x in e["cuentas"] if x.get("codigo") in codigos) + \
               sum(1 for x in e["cuentas"] if plano(x.get("nombre") or "") in nombres)
    return sorted(ejemplos, key=lambda e: -parecido(e))[:n]


# ------------------------------------------------------------------ la llamada y la validación
def crear_cliente():
    if os.getenv("PROVEEDOR", "vertex") == "vertex":
        from anthropic import AsyncAnthropicVertex
        return AsyncAnthropicVertex(project_id=os.environ["GCP_PROYECTO"], region=os.getenv("VERTEX_REGION", "global"), max_retries=4)
    from anthropic import AsyncAnthropic
    return AsyncAnthropic(max_retries=4)


MAX_TOKENS = int(os.getenv("MAX_TOKENS_MAPA", "32000"))


def _ajustar(pedido, extras, error, herramienta):
    """Quita o cambia el parámetro que el modelo rechazó. Devuelve False si el error es otro."""
    if "temperature" in error and "temperature" in extras:
        extras.pop("temperature")
    elif "tool_choice" in error and pedido["tool_choice"].get("type") != "auto":
        # hay modelos que no aceptan forzar la herramienta: se deja en automático y se pide por escrito
        pedido["tool_choice"] = {"type": "auto"}
        pedido["messages"] = [{"role": "user", "content": pedido["messages"][0]["content"] +
                               f"\n\nResponde únicamente llamando a la herramienta {herramienta}, sin texto antes ni después."}]
    elif "max_tokens" in error and pedido["max_tokens"] > 8192:
        pedido["max_tokens"] = 8192
    else:
        return False
    return True


async def preguntar(claude, texto, uso):
    return await _llamar(claude, texto, HERRAMIENTA, uso, MAX_TOKENS, ("categorias", "cuentas", "notas"))


async def _llamar(claude, texto, herramienta, uso, max_tokens, listas, modelo=None):
    nombre = herramienta["name"]
    # el prompt de sistema es igual en todas las llamadas: se guarda en caché y las siguientes lo pagan mucho más barato
    sistema = [{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}]
    pedido = dict(model=modelo or MODELO, max_tokens=max_tokens, system=sistema, tools=[herramienta],
                  tool_choice={"type": "tool", "name": nombre}, messages=[{"role": "user", "content": texto}])
    extras, r = {"temperature": 0}, None
    for _ in range(5):          # si el modelo rechaza un parámetro, se ajusta y se reintenta
        try:
            async with claude.messages.stream(**{**pedido, **extras}) as s:
                r = await s.get_final_message()
            break
        except Exception as e:
            if not _ajustar(pedido, extras, str(e).lower(), nombre):
                raise
    if r is None:
        raise RuntimeError("el modelo rechazó los parámetros de la llamada")
    uso["tokens_entrada"] = uso.get("tokens_entrada", 0) + r.usage.input_tokens
    uso["tokens_salida"] = uso.get("tokens_salida", 0) + r.usage.output_tokens
    for k, campo in (("tokens_cache_leidos", "cache_read_input_tokens"), ("tokens_cache_escritos", "cache_creation_input_tokens")):
        uso[k] = uso.get(k, 0) + (getattr(r.usage, campo, 0) or 0)
    if r.stop_reason == "max_tokens" or not uso.get("corte"):
        uso["corte"] = r.stop_reason
    bloque = next((b for b in r.content if b.type == "tool_use"), None)
    if not bloque:
        raise RuntimeError(f"el modelo contestó con texto en lugar de usar la herramienta {nombre}")
    resp = dict(bloque.input)
    for k in listas:          # a veces la lista llega como texto JSON
        if isinstance(resp.get(k), str):
            try:
                resp[k] = json.loads(resp[k])
            except ValueError:
                resp[k] = []
    return resp


# ------------------------------------------------------------------ clientes con muchas cuentas: por partes
CUENTAS_POR_LLAMADA = int(os.getenv("CUENTAS_POR_LLAMADA", "80"))
LLAMADAS_A_LA_VEZ = int(os.getenv("LLAMADAS_A_LA_VEZ", "4"))
# modelo para asignar las cuentas por partes; por omisión el mismo del alta. Con MODELO_ASIGNAR=claude-haiku-5-5 cuesta
# bastante menos, pero hay que medir con medir_alta.py que la calidad se sostenga.
MODELO_ASIGNAR = os.getenv("MODELO_ASIGNAR") or None
_props = HERRAMIENTA["input_schema"]["properties"]
HERRAMIENTA_CATEGORIAS = {
    "name": "definir_categorias",
    "description": "Entrega las categorías de Ingreso, Costo y Gasto de este cliente y las notas. Todavía sin asignar cuentas.",
    "input_schema": {"type": "object", "properties": {"categorias": _props["categorias"], "notas": _props["notas"]},
                     "required": ["categorias", "notas"]},
}
HERRAMIENTA_ASIGNAR = {
    # una línea de texto por cuenta en lugar de un objeto: la respuesta sale de la mitad de largo (y de costo)
    "name": "asignar_cuentas",
    "description": "Entrega la asignación de cada cuenta de esta parte, una línea por cuenta.",
    "input_schema": {"type": "object", "properties": {"lineas": {
        "type": "array", "items": {"type": "string"},
        "description": "Una por cuenta: «código | sección | categoría | concepto». Sección: Ingreso, Costo, Gasto, Otras Cuentas, "
                       "Activo o Pasivo y Capital. Concepto solo en Ingreso, Costo y Gasto (en las demás déjalo vacío)."}},
        "required": ["lineas"]},
}


def _de_lineas(lineas):
    cuentas = []
    for l in lineas or []:
        p = [x.strip() for x in str(l).split("|")]
        if len(p) >= 3 and p[0]:
            cuentas.append({"codigo": p[0], "seccion": p[1], "categoria": p[2], "concepto": p[3] if len(p) > 3 else ""})
    return cuentas


async def _por_partes(claude, cliente, giro, cuentas, armado, ejemplos, uso):
    """Con muchas cuentas, una sola respuesta no alcanza: primero se definen las categorías viendo todo, y luego
    las cuentas se asignan por partes, varias llamadas a la vez, todas con las mismas categorías."""
    texto = mensaje(cliente, giro, cuentas, armado, ejemplos, compacto=True)
    primero = await _llamar(claude, texto + "\n\nPASO 1 DE 2: define solo las categorías de Ingreso, Costo y Gasto de este "
                            "cliente y escribe las notas, con la herramienta definir_categorias. Las cuentas se asignan después.",
                            HERRAMIENTA_CATEGORIAS, uso, 8000, ("categorias", "notas"))
    categorias = primero.get("categorias") or []
    lista_cats = "\n".join(f"- {c.get('seccion')} › {c.get('nombre')}: {c.get('que_incluye', '')}" for c in categorias)
    indice = indice_precedentes(ejemplos) if ejemplos else None
    ingreso = sum(r["valor"] for r in armado if r["seccion"] == "Ingreso" and r["valor"] > 0)
    filas = [r for r in armado if r["codigo"]]
    partes = [filas[i:i + CUENTAS_POR_LLAMADA] for i in range(0, len(filas), CUENTAS_POR_LLAMADA)]
    limite = asyncio.Semaphore(LLAMADAS_A_LA_VEZ)

    async def una(parte, n):
        t = "\n".join([f"CLIENTE: {cliente}", f"Giro: {giro or 'no informado'}", "",
                        "CATEGORÍAS YA DEFINIDAS PARA ESTE CLIENTE (usa exactamente estos nombres en Ingreso, Costo y Gasto):",
                        lista_cats, "",
                        f"PASO 2 DE 2, PARTE {n} DE {len(partes)}: asigna cada una de estas cuentas con la herramienta "
                        "asignar_cuentas, una línea «código | sección | categoría | concepto» por cuenta, sin omitir ninguna. "
                        "Otras Cuentas y Balance usan sus categorías fijas.", "",
                        "CUENTAS (código | nombre | dentro de | importe | sugerencia de las reglas | precedentes de los analistas):",
                        texto_cuentas(cuentas, parte, ingreso, indice)])
        async with limite:
            u = {}
            r = await _llamar(claude, t, HERRAMIENTA_ASIGNAR, u, 16000, ("lineas",), MODELO_ASIGNAR)
            return _de_lineas(r.get("lineas")) or r.get("cuentas") or [], u

    resultados = await asyncio.gather(*[una(p, i + 1) for i, p in enumerate(partes)])
    asignadas = []
    for lista, u in resultados:
        asignadas += lista
        uso["tokens_entrada"] = uso.get("tokens_entrada", 0) + u.get("tokens_entrada", 0)
        uso["tokens_salida"] = uso.get("tokens_salida", 0) + u.get("tokens_salida", 0)
        for k in ("tokens_cache_leidos", "tokens_cache_escritos"):
            uso[k] = uso.get(k, 0) + u.get(k, 0)
        if u.get("corte") == "max_tokens":
            uso["corte"] = "max_tokens"
    uso["llamadas"] = 1 + len(partes)
    return {"categorias": categorias, "cuentas": asignadas, "notas": primero.get("notas") or []}


def validar(respuesta, cuentas, armado, cliente, nivel_balance):
    """Revisa la respuesta de la IA contra las reglas del modelo y arma el mapa.
    Lo que la IA contestó mal o no contestó se queda con la propuesta por reglas y se anota."""
    avisos = []
    por_codigo = {c["codigo"]: c for c in cuentas}
    base = {r["codigo"]: r for r in armado if r["codigo"]}
    cats = {}
    for c in respuesta.get("categorias") or []:
        if c.get("seccion") in ER_LIBRES and c.get("nombre"):
            cats.setdefault(c["seccion"], {})[plano(c["nombre"])] = c
    for s, d in cats.items():
        if len(d) > MAX_CATEGORIAS:
            avisos.append(f"{s}: propuso {len(d)} categorías y el modelo admite {MAX_CATEGORIAS}; hay que juntar.")
    mapa = {"cliente": cliente, "estado": "propuesto", "nivel_balance": nivel_balance, "modelo": MODELO,
            "categorias": [{k: c.get(k) for k in ("seccion", "segmento", "nombre", "que_incluye")} for d in cats.values() for c in d.values()],
            "cuentas": {}, "ajustes": [], "notas": [str(n) for n in (respuesta.get("notas") or [])]}
    vistas = set()
    for x in respuesta.get("cuentas") or []:
        cod = str(x.get("codigo", "")).strip()
        if cod not in base:
            avisos.append(f"{cod}: la IA respondió una cuenta que no se le pidió; se ignora.")
            continue
        if cod in vistas:
            continue
        r, c = base[cod], por_codigo[cod]
        sec, cat, concepto = x.get("seccion"), str(x.get("categoria", "")).strip(), (x.get("concepto") or "").strip() or None
        es_balance = c["tipo"] == "balance"
        if es_balance != (sec in ("Activo", "Pasivo y Capital")):
            avisos.append(f"{cod} {c['nombre']}: la IA la puso en {sec} y es cuenta de {'balance' if es_balance else 'resultados'}; se queda como {r['seccion']}.")
            continue
        familia = " ".join([plano(c["nombre"])] + [plano(por_codigo[p]["nombre"]) for p in _ancestros(c, por_codigo)])
        if not es_balance and re.search(r"DEPRECIACI|AMORTIZACI", familia) and (sec, plano(cat)) != ("Otras Cuentas", plano(OTRAS[0])):
            avisos.append(f"{cod} {c['nombre']}: es depreciación; se manda a Otras Cuentas aunque la IA dijo {sec} › {cat}.")
            sec, cat, concepto = "Otras Cuentas", OTRAS[0], None
        segmento = None
        if sec in FIJAS:
            oficial = next((n for n in FIJAS[sec] if plano(n) == plano(cat)), None)
            if not oficial:
                avisos.append(f"{cod} {c['nombre']}: '{cat}' no es categoría de {sec}; se queda con la de reglas ({r['categoria']}).")
                continue
            cat, concepto = oficial, None
        else:
            definida = cats.get(sec, {}).get(plano(cat))
            if not definida:     # la categoría manda: si la definió en otro bloque, la cuenta va a ese bloque
                otras = [s2 for s2 in ER_LIBRES if plano(cat) in cats.get(s2, {})]
                if len(otras) == 1:
                    avisos.append(f"{cod} {c['nombre']}: la IA dijo {sec} con una categoría de {otras[0]} ('{cat}'); se toma {otras[0]}.")
                    sec, definida = otras[0], cats[otras[0]][plano(cat)]
            if not definida:
                avisos.append(f"{cod} {c['nombre']}: la categoría '{cat}' no está entre las que la IA definió para {sec}; queda por definir.")
                continue
            cat, segmento = definida["nombre"], f"{sec}_{definida.get('segmento')}"
            if not concepto:
                avisos.append(f"{cod} {c['nombre']}: sin concepto; se usa el nombre de la cuenta.")
                concepto = c["nombre"]
        vistas.add(cod)
        mapa["cuentas"][cod] = {"nombre": c["nombre"], "seccion": sec, "categoria": cat, "segmento": segmento, "concepto": concepto}
    usadas = {(m["seccion"], plano(m["categoria"])) for m in mapa["cuentas"].values()}
    for c in list(mapa["categorias"]):                    # una categoría sin cuentas no ocupa casilla
        if (c["seccion"], plano(c["nombre"])) not in usadas:
            mapa["categorias"].remove(c)
            avisos.append(f"{c['seccion']} › {c['nombre']}: la IA la definió y no le asignó ninguna cuenta; se quitó.")
    faltan = [cod for cod in base if cod not in vistas]
    if faltan:
        avisos.append(f"{len(faltan)} cuentas sin respuesta válida de la IA: quedan con la propuesta por reglas.")
    return mapa, avisos


HERRAMIENTA_CONCEPTOS = {
    "name": "juntar_conceptos",
    "description": "Entrega los conceptos ya agrupados de cada categoría.",
    "input_schema": {"type": "object", "properties": {"grupos": {"type": "array", "items": {"type": "object", "properties": {
        "seccion": {"type": "string"}, "categoria": {"type": "string"},
        "conceptos": {"type": "array", "items": {"type": "object", "properties": {
            "concepto": {"type": "string"}, "codigos": {"type": "array", "items": {"type": "string"}}},
            "required": ["concepto", "codigos"]}}},
        "required": ["seccion", "categoria", "conceptos"]}}}, "required": ["grupos"]},
}


def categorias_pasadas(mapa):
    conceptos = {}
    for m in mapa["cuentas"].values():
        if m["concepto"]:
            conceptos.setdefault((m["seccion"], m["categoria"]), set()).add(plano(m["concepto"]))
    return [k for k, v in conceptos.items() if len(v) > estados.MAX_CONCEPTOS]


async def juntar_conceptos(claude, mapa, armado, uso):
    """Segunda pregunta, solo si alguna categoría pasó del tope: que junte conceptos."""
    pasadas = categorias_pasadas(mapa)
    valor = {r["codigo"]: r["valor"] for r in armado if r["codigo"]}
    lineas = [f"Estas categorías tienen más de {estados.MAX_CONCEPTOS} conceptos y el modelo solo muestra {estados.MAX_CONCEPTOS}. "
              f"Junta las cuentas parecidas en a lo más {estados.MAX_CONCEPTOS} conceptos por categoría, con nombres de resumen. "
              "Incluye todas las cuentas de cada categoría, cada una en un solo concepto."]
    for sec, cat in pasadas:
        lineas.append(f"\n{sec} › {cat}")
        lineas += [f"{cod} | {m['nombre']} | {round(valor.get(cod, 0)):,}" for cod, m in mapa["cuentas"].items()
                   if (m["seccion"], m["categoria"]) == (sec, cat)]
    pedido = dict(model=MODELO, max_tokens=8000, system=SISTEMA, tools=[HERRAMIENTA_CONCEPTOS],
                  tool_choice={"type": "tool", "name": "juntar_conceptos"}, messages=[{"role": "user", "content": "\n".join(lineas)}])
    extras, r = {"temperature": 0}, None
    for _ in range(4):
        try:
            r = await claude.messages.create(**{**pedido, **extras})
            break
        except Exception as e:
            if not _ajustar(pedido, extras, str(e).lower(), "juntar_conceptos"):
                raise
    if r is None:
        raise RuntimeError("el modelo rechazó los parámetros de la llamada")
    uso["tokens_entrada"] = uso.get("tokens_entrada", 0) + r.usage.input_tokens
    uso["tokens_salida"] = uso.get("tokens_salida", 0) + r.usage.output_tokens
    bloque = next((b for b in r.content if b.type == "tool_use"), None)
    grupos = (bloque.input or {}).get("grupos") if bloque else []
    if isinstance(grupos, str):
        try:
            grupos = json.loads(grupos)
        except ValueError:
            grupos = []
    for g in grupos or []:
        for c in g.get("conceptos") or []:
            for cod in c.get("codigos") or []:
                m = mapa["cuentas"].get(str(cod).strip())
                if m and (m["seccion"], plano(m["categoria"])) == (g.get("seccion"), plano(g.get("categoria", ""))) and c.get("concepto"):
                    m["concepto"] = str(c["concepto"]).strip()


def _ancestros(c, por_codigo):
    p = c["padre"]
    while p:
        yield p
        p = por_codigo[p]["padre"]


async def proponer_mapa(cuentas, cliente, giro, nivel_balance=1, claude=None, ejemplos=None, uso=None):
    armado = estados.armar(cuentas, {"nivel_balance": nivel_balance})
    uso = uso if uso is not None else {}
    if sum(1 for r in armado if r["codigo"]) > CUENTAS_POR_LLAMADA:
        respuesta = await _por_partes(claude, cliente, giro, cuentas, armado, ejemplos or [], uso)
    else:
        respuesta = await preguntar(claude, mensaje(cliente, giro, cuentas, armado, ejemplos or []), uso)
    mapa, avisos = validar(respuesta, cuentas, armado, cliente, nivel_balance)
    if categorias_pasadas(mapa):
        try:
            await juntar_conceptos(claude, mapa, armado, uso)
        except Exception as e:
            log.warning("no se pudieron juntar conceptos: %s", e)
    for sec, cat in categorias_pasadas(mapa):
        avisos.append(f"{sec} › {cat}: más de {estados.MAX_CONCEPTOS} conceptos aun después de pedirle a la IA que los juntara; hay que juntarlos a mano.")
    if uso.get("corte") == "max_tokens":
        avisos.insert(0, "La respuesta de la IA se cortó por longitud: faltan cuentas.")
    return mapa, avisos


# ------------------------------------------------------------------ medir contra el modelo de un analista
def medir(mapa, cuentas, renglones_input, mes, analista=None):
    """Compara el mapa propuesto con el del analista. Las categorías de Ingreso, Costo y Gasto llevan
    nombres distintos, así que se empareja cada categoría propuesta con la del analista que más se le parece."""
    armado = estados.armar(cuentas, mapa)
    base = estados.armar(cuentas, {"nivel_balance": mapa.get("nivel_balance", 1)})
    if analista is None:      # sin mapa del analista, se liga su Input con las cuentas
        analista, _, _ = modelo_input.aprender_mapa(renglones_input, cuentas, base, mes, "", mapa.get("nivel_balance", 1))
    pares = [(r, analista["cuentas"][r["codigo"]]) for r in armado if r["codigo"] in analista["cuentas"]]
    res = {"cuentas": len(pares), "seccion": sum(r["seccion"] == a["seccion"] for r, a in pares), "cambios_seccion": [], "fijas": {}, "libres": {}}
    for r, a in pares:
        if r["seccion"] != a["seccion"]:
            res["cambios_seccion"].append((r["codigo"], r["nombre"], r["seccion"], a["seccion"], r["valor"]))
    for bloque, secs in (("Balance", ("Activo", "Pasivo y Capital")), ("Otras Cuentas", ("Otras Cuentas",))):
        sub = [(r, a) for r, a in pares if a["seccion"] in secs]
        res["fijas"][bloque] = (sum(r["seccion"] == a["seccion"] and plano(r["categoria"]) == plano(a["categoria"]) for r, a in sub), len(sub),
                                [(r["codigo"], r["nombre"], r["categoria"], a["categoria"]) for r, a in sub
                                 if not (r["seccion"] == a["seccion"] and plano(r["categoria"]) == plano(a["categoria"]))])
    for s in ER_LIBRES:
        sub = [(r, a) for r, a in pares if a["seccion"] == s]
        cruce = {}
        for r, a in sub:
            k = ((r["seccion"], r["categoria"]), a["categoria"])
            n, m = cruce.get(k, (0, 0.0))
            cruce[k] = (n + 1, m + abs(r["valor"]))
        usadas_ia, usadas_an, parejas = set(), set(), []
        for (ia, an), (n, m) in sorted(cruce.items(), key=lambda kv: -kv[1][1] - kv[1][0] * 1e-6):   # emparejar uno a uno, por monto
            if ia not in usadas_ia and an not in usadas_an:
                usadas_ia.add(ia); usadas_an.add(an); parejas.append((ia, an, n, m))
        res["libres"][s] = {"cuentas": len(sub), "monto": sum(abs(r["valor"]) for r, _ in sub),
                            "cuentas_ok": sum(p[2] for p in parejas), "monto_ok": sum(p[3] for p in parejas), "parejas": parejas,
                            "categorias_ia": sorted({r["categoria"] for r, _ in sub if r["seccion"] == s}),
                            "categorias_analista": sorted({a["categoria"] for _, a in sub})}
    return res


def imprimir_medicion(res):
    print(f"\nContra el analista ({res['cuentas']} cuentas)")
    print(f"  Misma sección: {res['seccion']} de {res['cuentas']}")
    for cod, nom, ia, an, v in res["cambios_seccion"][:25]:
        print(f"    {cod} {nom[:45]}: IA {ia} / analista {an} ({v:,.0f})")
    for bloque, (ok, n, dif) in res["fijas"].items():
        print(f"  {bloque}, misma categoría: {ok} de {n}")
        for cod, nom, ia, an in dif[:25]:
            print(f"    {cod} {nom[:45]}: IA {ia} / analista {an}")
    for s, d in res["libres"].items():
        if not d["cuentas"]:
            continue
        pct = f"{d['monto_ok'] / d['monto']:.0%}" if d["monto"] else "-"
        print(f"  {s}: {d['cuentas_ok']} de {d['cuentas']} cuentas caen en la categoría equivalente ({pct} del monto)")
        print(f"    IA:       {'; '.join(d['categorias_ia'])}")
        print(f"    Analista: {'; '.join(d['categorias_analista'])}")
        for (sec_ia, cat_ia), an, n, m in d["parejas"]:
            print(f"    {sec_ia} › {cat_ia}  ≈  {an}  ({n} cuentas, {m:,.0f})")


# ------------------------------------------------------------------ línea de comandos
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="accion", required=True)
    e = sub.add_parser("ejemplo")
    e.add_argument("input"); e.add_argument("--cliente", required=True); e.add_argument("--giro", default="")
    q = sub.add_parser("proponer")
    q.add_argument("balanza"); q.add_argument("--cliente", required=True); q.add_argument("--giro", default="")
    q.add_argument("--nivel-balance", default="1"); q.add_argument("--salida", required=True)
    q.add_argument("--comparar"); q.add_argument("--mes", help="mes del crudo a usar (y a comparar), AAAA-MM")
    q.add_argument("--saldos", help="solo libro mayor: saldos al arranque"); q.add_argument("--sin-ejemplos", action="store_true")
    q.add_argument("--analista", help="mapa ya hecho por el analista (mapas/x.json) contra el cual medir, en lugar de --comparar")
    q.add_argument("--ver-mensaje", action="store_true", help="muestra lo que se le mandaría a la IA y termina, sin llamarla")
    a = p.parse_args()

    if a.accion == "ejemplo":
        ruta, ej = guardar_ejemplo(a.input, a.cliente, a.giro)
        print(f"Ejemplo guardado en {ruta}: {len(ej['cuentas'])} cuentas; " +
              "; ".join(f"{s}: {len(ej['categorias'].get(s, []))} categorías" for s in ER_LIBRES))
        return

    for ruta in (a.balanza, a.comparar, a.analista):
        if ruta and not os.path.exists(ruta):
            sys.exit(f"No encuentro el archivo: {ruta}")
    if a.comparar and not a.mes:
        sys.exit("Falta --mes AAAA-MM")
    try:                      # reconoce el formato del crudo y lo lleva a la balanza del mes
        import formatos
        ruta_balanza, _, notas_formato = formatos.a_balanza(a.balanza, a.mes, a.saldos)
    except ValueError as err:
        sys.exit(str(err))
    print(notas_formato[0])
    cuentas = balanza.leer(ruta_balanza)
    rev = balanza.revisar(cuentas)
    if not all(ok for _, ok, _ in rev[:2]):
        sys.exit("La balanza no cuadra: " + "; ".join(f"{n}: {d}" for n, ok, d in rev if not ok))
    nivel = "hoja" if a.nivel_balance == "hoja" else int(a.nivel_balance)
    ejemplos = [] if a.sin_ejemplos else cargar_ejemplos(excepto=a.cliente)
    print(f"Balanza: {len(cuentas)} cuentas. Ejemplos de otros clientes: {', '.join(x['cliente'] for x in ejemplos) or 'ninguno'}. Modelo: {MODELO}")
    if a.ver_mensaje:
        armado = estados.armar(cuentas, {"nivel_balance": nivel})
        texto = mensaje(a.cliente, a.giro, cuentas, armado, ejemplos)
        print(texto[:6000] + f"\n...\n[{len(texto):,} caracteres en total, más {len(SISTEMA):,} de instrucciones]")
        return
    uso = {}
    try:
        mapa, avisos = asyncio.run(proponer_mapa(cuentas, a.cliente, a.giro, nivel, crear_cliente(), ejemplos, uso))
    except Exception as err:
        pista = "\n¿Corriste 'source entorno.sh' en esta terminal?" if re.search(r"api.?key|authentication|auth_token|401", str(err), re.I) else ""
        sys.exit(f"La IA no respondió: {type(err).__name__}: {str(err)[:300]}{pista}")
    with open(a.salida, "w", encoding="utf-8") as f:
        json.dump(mapa, f, ensure_ascii=False, indent=1)
    print(f"Tokens: {uso.get('tokens_entrada', 0):,} de entrada, {uso.get('tokens_salida', 0):,} de salida")
    print(f"\nMapa PROPUESTO guardado en {a.salida}: {len(mapa['cuentas'])} cuentas clasificadas")
    for s in ER_LIBRES:
        for c in sorted((c for c in mapa["categorias"] if c["seccion"] == s), key=lambda c: c["segmento"] or 0):
            n = sum(1 for m in mapa["cuentas"].values() if m["seccion"] == s and m["categoria"] == c["nombre"])
            print(f"  {s}_{c['segmento']}  {c['nombre']}  ({n} cuentas): {c['que_incluye']}")
    if mapa["notas"]:
        print("\nNotas de la IA para el analista")
        for n in mapa["notas"]:
            print(f"  - {n}")
    if avisos:
        print("\nAvisos de la validación")
        for x in avisos[:40]:
            print(f"  OJO  {x}")
    armado = estados.armar(cuentas, mapa)
    print("\nRevisiones del Input con el mapa propuesto")
    for nombre, ok, detalle in estados.revisar(cuentas, armado):
        print(f"  {'OK  ' if ok else 'OJO '} {nombre}: {detalle}")
    if a.analista:
        imprimir_medicion(medir(mapa, cuentas, [], None, estados.cargar_mapa(a.analista)))
    elif a.comparar:
        imprimir_medicion(medir(mapa, cuentas, modelo_input.leer(a.comparar), a.mes))


if __name__ == "__main__":
    main()
