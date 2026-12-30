"""Censo de formatos: recorre una carpeta con una subcarpeta por cliente y dice qué es cada archivo.

De cada hoja de cada archivo: qué formato es y, si ya hay lector para ese formato, lo corre de verdad
y revisa que cuadre. Al final, por cliente: si tiene modelo, qué crudo trae y si el agente ya lo lee.

  python3 censo.py datos/clientes                      # resumen en pantalla
  python3 censo.py datos/clientes --salida censo.xlsx  # y el detalle en Excel (hojas Clientes, Archivos, Hojas)
  python3 censo.py datos/clientes --json censo.json --contra censo.json   # guarda el resultado y avisa de retrocesos

Lee más rápido y tolera más archivos si está instalado python-calamine (pip install python-calamine xlrd).
No usa IA ni base de datos, y no modifica nada de la carpeta.
"""
import argparse, collections, csv, json, os, re, sys
import balanza, contpaqi, formatos, mayor
from balanza import numero, plano

MAX_FILAS_BALANZA = 20000


# ------------------------------------------------------------------ leer cualquier libro
def libro(ruta):
    """[(hoja, filas)] con todas las filas de cada hoja. Tolera .xls viejos, .xls que son texto y xlsx dañados."""
    ext = ruta.lower().rsplit(".", 1)[-1]
    if ext == "csv":
        for cod in ("utf-8-sig", "latin-1"):
            try:
                with open(ruta, encoding=cod, newline="") as f:
                    return [("", [list(r) for r in csv.reader(f)])]
            except UnicodeDecodeError:
                continue
    cabeza = open(ruta, "rb").read(4)
    if cabeza[:2] in (b"\xff\xfe", b"\xfe\xff"):                 # "Excel" que en realidad es texto con tabuladores
        texto = open(ruta, "rb").read().decode("utf-16", "replace")
        return [("", [linea.split("\t") for linea in texto.splitlines()])]
    try:
        import python_calamine
        wb = python_calamine.CalamineWorkbook.from_path(ruta)
        return [(n, wb.get_sheet_by_name(n).to_python()) for n in wb.sheet_names]
    except ImportError:
        pass
    if ext in ("xlsx", "xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
        salida = []
        for ws in wb.worksheets:
            ws.reset_dimensions()
            salida.append((ws.title, [list(f) for f in ws.iter_rows(values_only=True)]))
        return salida
    import xlrd
    wb = xlrd.open_workbook(ruta)
    return [(sh.name, [sh.row_values(i) for i in range(sh.nrows)]) for sh in wb.sheets()]


# ------------------------------------------------------------------ qué es cada hoja
FAMILIAS = {
    "balanza_mensual": "Balanza de comprobación de un mes",
    "balanza_otra": "Balanza de comprobación con otro acomodo",
    "balanzas_por_mes": "Balanzas con un mes por columna",
    "estados_por_mes": "Estados por mes que imprime el sistema",
    "mayor_odoo": "Libro mayor de Odoo",
    "mayor_contpaqi": "Libro Mayor de CONTPAQi",
    "auxiliar_coi": "Auxiliares de Aspel COI",
    "auxiliar_contpaqi": "Auxiliar de CONTPAQi",
    "base_plana": "Base plana de movimientos",
    "auxiliar_anual": "Auxiliar anual de otro sistema",
    "auxiliar_otro": "Auxiliar o libro de movimientos de otro sistema",
    "modelo_eeff": "Base del skill de auxiliares",
    "estados_cliente": "Estados financieros ya armados por el cliente",
    "consolidado_financieros": "Archivo de trabajo de los financieros",
    "modelo_monthly": "Modelo de Monthly",
    "modelo_plataforma": "Modelo Plataforma (acomodo nuevo)",
    "soporte_cfdi": "Soporte: facturas (CFDI)",
    "soporte_nomina": "Soporte: nómina",
    "soporte_auxiliar": "Soporte: detalle de unas cuantas cuentas",
    "otro": "Otro (soporte, tablas, notas)",
    "vacia": "Hoja vacía",
}
CRUDO = ("balanza_mensual", "balanza_otra", "balanzas_por_mes", "mayor_odoo", "mayor_contpaqi", "auxiliar_coi", "auxiliar_contpaqi",
         "base_plana", "auxiliar_anual", "auxiliar_otro", "modelo_eeff", "estados_por_mes")
PESTANAS_MODELO = {"INPUT", "CALCULOS", "OUTPUT", "COVER", "TAGS", "ROE DUPONT", "APPENDIXES", "KPIS", "UDN", "COMPASS", "PLATAFORMA"}


MESES_LARGOS = {"ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"}


def familia(nombre, filas):
    cabeza = filas[:400]
    if not any(any(formatos._t(c) for c in f) for f in cabeza):
        return "vacia"
    if plano(nombre).strip() == "TD" or plano(nombre).startswith(("TABLA DINAMICA", "PIVOT")):
        return "otro"                        # una tabla dinámica resume otra hoja del libro: no es un crudo aparte
    arriba = " ¦ ".join(plano(c) for f in cabeza[:6] for c in f[:20] if formatos._t(c))
    de_mes = max((sum(1 for c in f if plano(c).strip() in MESES_LARGOS) for f in cabeza[:8]), default=0)
    if de_mes >= 3 and any(k in arriba for k in ("BALANCE GENERAL", "ESTADO DE RESULTADOS", "POSICION FINANCIERA")):
        import estados_mes                   # el estado que imprime el sistema, un mes por columna: no es una balanza
        import estados_codigo
        return "estados_por_mes" if estados_mes.leer_hoja(filas, nombre) or estados_codigo.leer_hoja(filas, nombre) else "estados_cliente"
    base = formatos._una_hoja(nombre, cabeza)
    texto = " ¦ ".join(plano(c) for f in cabeza[:40] for c in f[:20] if formatos._t(c))
    if base == "balanza_mensual" and not any(k in texto for k in ("SALDO", "CARGO", "ABONO", "DEBE", "HABER", "DEUDOR", "BALANZA")):
        base = "desconocido"                 # tiene cuentas y números, pero nada dice que sea una balanza
    if base != "desconocido":
        return base
    if "UUID" in texto and "RFC" in texto:
        return "soporte_cfdi"
    if "EMPLEADO" in texto and ("SUELDO" in texto or "PERCEPCION" in texto):
        return "soporte_nomina"
    if all(k in texto for k in ("SECCION", "CATEGORIA", "SUBCATEGORIA")):
        return "modelo_plataforma"
    saldos = any(k in texto for k in ("SALDO INICIAL", "SALDOS INICIALES", "SALDO ANTERIOR", "BALANCE INICIAL", "DEUDOR"))
    movs = any(k in texto for k in ("DEBE", "CARGO", "DEBITO"))
    fechas = sum(1 for f in cabeza for c in f[:4] if re.match(r"^\d{1,2}[/\-][A-Za-z0-9]{2,3}[/\-]\d{2,4}", formatos._t(c))
                 or (hasattr(c, "year") and not isinstance(c, (int, float))))
    if movs and ("POLIZA" in texto or "FECHA" in texto) and fechas >= 8:
        # ¿trae la contabilidad completa o es el detalle de unas cuantas cuentas que el cliente mandó de apoyo?
        codigos = {formatos._t(c)[:3] for f in filas for c in f[:2] if re.match(r"^\d{2,}([.\-]\d+)+$|^\d{8,}$", formatos._t(c))}
        return "auxiliar_otro" if len(codigos) >= 8 and len(filas) >= 100 else "soporte_auxiliar"
    if saldos and movs:
        return "balanza_otra"
    if any(k in texto for k in ("ESTADO DE RESULTADOS", "BALANCE GENERAL", "POSICION FINANCIERA", "BALANCE SHEET", "INCOME STATEMENT",
                                "PROFIT AND LOSS", "PERDIDAS Y GANANCIAS", "OPERATING STATEMENT")):
        return "estados_cliente"
    return "otro"


# ------------------------------------------------------------------ probar el lector de verdad
def probar(fam, filas):
    """Corre el lector que ya existe para esa familia. Devuelve (resultado, detalle).
    resultado: 'cuadra', 'incompleta' (cargos y abonos iguales al total del reporte, pero los saldos no dan cero),
    'no cuadra', 'no lee', 'sin lector' o '' (no aplica)."""
    if fam not in CRUDO:
        return "", ""
    if fam in ("auxiliar_anual", "auxiliar_otro"):
        return "sin lector", ""
    if fam in ("balanza_mensual", "balanza_otra") and len(filas) > MAX_FILAS_BALANZA:
        return "no lee", f"{len(filas):,} filas: demasiado grande para ser una balanza"
    try:
        if fam in ("balanza_mensual", "balanza_otra"):
            cuentas = balanza.leer(filas)
            if len(cuentas) < 15 or not any(abs(c["sf"]) >= 1 for c in cuentas):
                return "no lee", f"{len(cuentas)} cuentas con saldo: no parece una balanza completa"
            rev = balanza.revisar(cuentas)
            ok = all(o for _, o, _ in rev[:2])
            if not ok and rev[0][1] and _coincide_con_el_total(cuentas, filas):
                # leyó los mismos cargos y abonos que suma el propio reporte, pero los saldos no dan cero:
                # o al reporte le faltan cuentas (capital, por ejemplo) o falta entender cómo acomoda sus saldos
                return "incompleta", f"{len(cuentas)} cuentas; cargos y abonos iguales al total del reporte; {rev[1][0]}: {rev[1][2]}"[:200]
            return ("cuadra" if ok else "no cuadra"), f"{len(cuentas)} cuentas" + ("" if ok else "; " + "; ".join(f"{n}: {d}" for n, o, d in rev[:2] if not o)[:160])
        if fam in ("mayor_contpaqi", "auxiliar_contpaqi", "auxiliar_coi"):
            import auxiliar_coi
            cuentas, info = (auxiliar_coi if fam == "auxiliar_coi" else contpaqi).leer(filas)
            rev = contpaqi.revisar(cuentas, info)
            ok = all(o for _, o, _ in rev)
            return ("cuadra" if ok else "no cuadra"), (f"{len(cuentas)} cuentas, {info['meses'][0] if info['meses'] else '?'} a {info['meses'][-1] if info['meses'] else '?'}"
                                                         + ("" if ok else "; " + "; ".join(f"{n}: {d}" for n, o, d in rev if not o)[:160]))
        if fam in ("base_plana", "modelo_eeff"):
            import base_plana
            nombres, mov, saldos, info = base_plana.leer(filas)
            rev = base_plana.revisar(mov, saldos, info)
            detalle = f"{len(nombres)} cuentas, {info['meses'][0]} a {info['meses'][-1]}, saldos iniciales: {info['saldos']}"
            if not rev[0][1]:
                # una base que solo trae cuentas de costo y gasto (el "detalle de egresos" que arma el cliente) no puede
                # cuadrar: le falta la otra mitad de cada póliza. Sirve para el estado de resultados, no para el balance
                de_resultados = sum(1 for k in nombres if balanza.tipo_de(balanza.tramo_que_manda(balanza.segmentos(k))[0]) == "resultados")
                if nombres and (de_resultados >= 0.7 * len(nombres) or len(nombres) < 8):
                    return "parcial", detalle + "; detalle de unas cuentas (casi todas de resultados), no la contabilidad completa: sirve para el estado de resultados, no para el balance"
                return "no cuadra", detalle + f"; cargos y abonos {rev[0][2]}"
            if len(rev) < 2 or not rev[1][1]:
                return "incompleta", detalle + (f"; {rev[1][2]}" if len(rev) > 1 else "")
            return "cuadra", detalle
        if fam == "mayor_odoo":
            nombres, mov, _ = mayor.leer_mayor(filas)
            debe = sum(par[0] for c in mov.values() for par in c.values())
            haber = sum(par[1] for c in mov.values() for par in c.values())
            meses = sorted({m for c in mov.values() for m in c})
            if not meses:
                return "no lee", "sin movimientos con fecha"
            ok = abs(debe - haber) < 1
            return ("cuadra" if ok else "no cuadra"), f"{len(nombres)} cuentas, {meses[0]} a {meses[-1]}" + ("" if ok else f"; debe {debe:,.0f} / haber {haber:,.0f}")
        if fam == "balanzas_por_mes":
            cuentas, meses, _ = formatos.leer_por_mes(filas)
            mal = 0
            for mes in meses[1:]:                          # el primero no tiene saldo anterior
                b = balanza.leer([mayor.ENCABEZADO] + formatos.balanza_de_por_mes(cuentas, meses, mes))
                mal += not all(o for _, o, _ in balanza.revisar(b)[:2])
            return ("cuadra" if not mal else "no cuadra"), f"{len(cuentas)} cuentas, {meses[0]} a {meses[-1]}" + (f"; cuadran {len(meses) - 1 - mal} de {len(meses) - 1} meses" if mal else "")
    except Exception as e:                                   # un lector que truena también es un resultado del censo
        return "no lee", f"{type(e).__name__}: {str(e)[:140]}"
    return "", ""


def _coincide_con_el_total(cuentas, filas):
    """¿El reporte trae un renglón de totales con los mismos cargos y abonos que se leyeron?"""
    tope = [c for c in cuentas if not c["padre"]]
    car, abo = sum(c["cargos"] for c in tope), sum(c["abonos"] for c in tope)
    if car < 1:
        return False
    for f in filas[-60:]:
        nums = [v for v in (numero(c) for c in f) if isinstance(v, float)]
        if sum(1 for v in nums if abs(v - car) < 1) >= 1 and sum(1 for v in nums if abs(v - abo) < 1) >= (2 if abs(car - abo) < 1 else 1):
            return True
    return False


# ------------------------------------------------------------------ recorrer
def un_archivo(args):
    raiz, rel = args
    ruta = os.path.join(raiz, rel)
    partes = rel.split(os.sep)
    cliente = re.sub(r"\s*-\s*crudo.*$", "", partes[0] if len(partes) > 1 else os.path.splitext(partes[0])[0], flags=re.I).strip()
    r = {"cliente": cliente, "archivo": rel, "bytes": os.path.getsize(ruta), "hojas": [], "error": ""}
    if os.path.basename(rel).startswith(("~$", "_$", ".")):
        r["error"] = "archivo temporal"
        return r
    if rel.lower().rsplit(".", 1)[-1] not in ("xlsx", "xlsm", "xls", "csv"):
        r["error"] = "no es Excel ni CSV"
        return r
    try:
        hojas = libro(ruta)
    except Exception as e:
        r["error"] = f"no se pudo abrir: {type(e).__name__}: {str(e)[:120]}"
        return r
    for nombre, filas in hojas:
        fam = familia(nombre, filas)
        resultado, detalle = probar(fam, filas)
        if resultado in ("no cuadra", "incompleta") and any(plano(x).startswith("ERROR, LOS SALDOS") for f in filas[-15:] for x in f[:3]):
            detalle += "; el propio sistema del cliente marca: Error, los saldos iniciales no coinciden"
        if fam == "balanzas_por_mes":
            # una tabla con meses por columna que no trae catálogo, o trae un puñado de cuentas, es un resumen del
            # cliente o del analista, no contabilidad: no cuenta como crudo
            pocas = re.match(r"^(\d+) cuentas", detalle)
            if "no es una balanza por mes" in detalle or (pocas and int(pocas.group(1)) < 15):
                fam, resultado = "otro", ""
        if fam == "auxiliar_contpaqi":
            # el auxiliar de una o dos cuentas es el soporte de un ajuste, no la contabilidad del mes
            pocas = re.match(r"^(\d+) cuentas", detalle)
            if pocas and int(pocas.group(1)) < 5:
                fam, resultado = "otro", ""
        r["hojas"].append({"hoja": nombre, "filas": len(filas), "familia": fam, "resultado": resultado, "detalle": detalle})
    de_estados = [h for h in r["hojas"] if h["familia"] == "estados_por_mes"]
    if de_estados:
        # un estado solo no se puede comprobar: se junta el balance con el estado de resultados (de este archivo o de otro
        # de la carpeta) y se ve en cuántos meses Activo = Pasivo + Capital + resultado acumulado
        import estados_mes
        try:
            import estados_codigo
            if estados_codigo._de_un_archivo(ruta):
                cuentas, meses, notas, periodo = estados_codigo.juntar(ruta)
                mal = [m for m, d in estados_codigo.revisar(cuentas, meses, periodo) if abs(d) >= 1]
            else:
                cuentas, meses, notas = estados_mes.juntar(ruta)
                mal = [m for m, d in estados_mes.revisar(cuentas, meses) if abs(d) >= 1]
            falta = any("OJO falta" in n for n in notas)
            resultado = "incompleta" if falta else "cuadra" if len(meses) >= 2 and not [m for m in mal if m != meses[-1]] else "no cuadra"
            detalle = f"{len(cuentas)} cuentas, {meses[0]} a {meses[-1]}" + ("; falta el otro estado" if falta else
                                                                          f"; cuadran {len(meses) - len(mal)} de {len(meses)} meses" if mal else "")
        except Exception as e:
            resultado, detalle = "no lee", f"{type(e).__name__}: {str(e)[:150]}"
        for h in de_estados:
            h["resultado"], h["detalle"] = resultado, detalle
    return r


def papel(archivo):
    """Qué es el archivo completo, por sus hojas."""
    fams = collections.Counter(h["familia"] for h in archivo["hojas"])
    nombres = {plano(h["hoja"]) for h in archivo["hojas"]}
    if fams["modelo_monthly"] or len(nombres & PESTANAS_MODELO) >= 3:
        return "modelo"
    if fams["modelo_plataforma"] >= 2:
        return "modelo"
    crudo = sum(fams[f] for f in CRUDO)
    if crudo:
        base = plano(os.path.basename(archivo["archivo"]))
        return "archivo de trabajo" if any(k in base for k in ("CONSOLIDADO", "ARCHIVO_DE_TRABAJO", "ARCHIVO DE TRABAJO", "CUADRADO")) or fams["consolidado_financieros"] else "crudo"
    if fams["consolidado_financieros"]:
        return "archivo de trabajo"
    if fams["estados_cliente"]:
        return "estados del cliente"
    if fams["soporte_cfdi"] or fams["soporte_nomina"] or fams["soporte_auxiliar"]:
        return "soporte"
    return "otro" if archivo["hojas"] else "sin leer"


def resumen_cliente(archivos):
    """Una línea por cliente: modelo, crudo y si el agente ya lo lee."""
    tiene_modelo = any(papel(a) == "modelo" for a in archivos)
    por_fam = collections.defaultdict(collections.Counter)
    for a in archivos:
        if papel(a) == "modelo":
            continue
        for h in a["hojas"]:
            if h["familia"] in CRUDO:
                por_fam[h["familia"]][h["resultado"]] += 1
    estados = any(papel(a) == "estados del cliente" for a in archivos)
    if any(c["cuadra"] for c in por_fam.values()):
        veredicto = "el agente ya lo lee"
    elif any(c["incompleta"] for c in por_fam.values()):
        veredicto = "lee todos los movimientos; los saldos no cuadran"
    elif any(c["no cuadra"] for c in por_fam.values()):
        veredicto = "lo lee pero no cuadra: revisar"
    elif any(c["parcial"] for c in por_fam.values()):
        veredicto = "solo trae el detalle de costos y gastos"
    elif por_fam:
        veredicto = "formato por dar de alta"
    elif estados:
        veredicto = "solo estados armados por el cliente"
    else:
        veredicto = "sin crudo contable en la carpeta"
    return {"modelo": tiene_modelo, "familias": {f: dict(c) for f, c in por_fam.items()}, "estados": estados, "veredicto": veredicto}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("carpeta")
    p.add_argument("--salida", help="guarda el detalle en Excel")
    p.add_argument("--json", help="guarda el detalle en JSON")
    p.add_argument("--contra", help="JSON de un censo anterior: avisa de las hojas que cuadraban y ya no")
    p.add_argument("--procesos", type=int, default=2)
    a = p.parse_args()
    if not os.path.isdir(a.carpeta):
        sys.exit(f"No encuentro la carpeta: {a.carpeta}")
    raiz = a.carpeta
    sub = [d for d in os.listdir(raiz) if os.path.isdir(os.path.join(raiz, d))]
    if len(sub) == 1 and not any(os.path.isfile(os.path.join(raiz, f)) for f in os.listdir(raiz) if not f.startswith(".")):
        raiz = os.path.join(raiz, sub[0])                    # la carpeta del zip dentro de la carpeta
    rels = sorted(os.path.relpath(os.path.join(d, f), raiz) for d, _, fs in os.walk(raiz) for f in fs if not f.startswith("."))
    from multiprocessing import Pool
    with Pool(a.procesos) as pool:
        archivos = []
        for i, r in enumerate(pool.imap_unordered(un_archivo, [(raiz, x) for x in rels]), 1):
            archivos.append(r)
            print(f"\r  {i} de {len(rels)} archivos", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    archivos.sort(key=lambda r: r["archivo"])
    por_cliente = collections.defaultdict(list)
    for r in archivos:
        por_cliente[r["cliente"]].append(r)
    res = {c: resumen_cliente(v) for c, v in por_cliente.items()}

    print(f"{len(por_cliente)} clientes, {len(archivos)} archivos, {sum(len(r['hojas']) for r in archivos):,} hojas\n")
    cuenta = collections.Counter(v["veredicto"] for v in res.values())
    for k, n in cuenta.most_common():
        print(f"  {n:3}  {k}")
    print(f"  {sum(1 for v in res.values() if v['modelo']):3}  traen modelo de Monthly\n")
    print("Formatos de crudo (clientes que lo traen · hojas · cuántas leyó y cuadraron)")
    for fam in CRUDO:
        cl = [c for c, v in res.items() if fam in v["familias"]]
        if cl:
            tot = collections.Counter()
            for c in cl:
                tot.update(res[c]["familias"][fam])
            n = sum(tot.values())
            print(f"  {FAMILIAS[fam]:48}{len(cl):3} clientes · {n:4} hojas · cuadra {tot['cuadra']}, incompleta {tot['incompleta']}, no cuadra {tot['no cuadra']}, no lee {tot['no lee']}, sin lector {tot['sin lector']}")
    parciales = sorted(((a["cliente"], h["hoja"], re.search(r"cuadran (\d+) de (\d+) meses", h["detalle"]))
                        for a in archivos for h in a["hojas"] if h["familia"] == "balanzas_por_mes" and papel(a) != "modelo"),
                       key=lambda t: -(int(t[2].group(1)) / int(t[2].group(2))) if t[2] else 0)
    parciales = [t for t in parciales if t[2] and int(t[2].group(1)) > 0]
    if parciales:
        print("\nBalanzas con un mes por columna que cuadran en parte (meses que cuadran)")
        for cliente, hoja, m in parciales:
            print(f"  {cliente[:24]:<24} {hoja[:28]:<28} {m.group(1):>3} de {m.group(2)}")
    marcadas = collections.Counter(a["cliente"] for a in archivos for h in a["hojas"] if "el propio sistema del cliente marca" in h["detalle"])
    if marcadas:
        print("\nHojas que no cuadran y que el propio sistema del cliente marca con error de saldos")
        for cliente, n in marcadas.most_common():
            print(f"  {cliente[:24]:<24} {n:>3}")
    print("\nPor cliente")
    for c in sorted(res, key=lambda c: (res[c]["veredicto"], c.upper())):
        v = res[c]
        fams = "; ".join(f"{FAMILIAS[f]} ({', '.join(f'{k} {n}' for k, n in d.items())})" for f, d in v["familias"].items())
        print(f"  {c[:26]:27}{'modelo' if v['modelo'] else 'SIN modelo':11}{v['veredicto']:38}{fams[:150]}")
    malos = [r for r in archivos if r["error"] and r["error"] != "archivo temporal"]
    if malos:
        print("\nArchivos que no se pudieron abrir")
        for r in malos:
            print(f"  {r['archivo']}: {r['error']}")
    if a.contra and os.path.exists(a.contra):
        with open(a.contra, encoding="utf-8") as f:
            antes = {(r["archivo"], h["hoja"]): h["resultado"] for r in json.load(f)["archivos"] for h in r["hojas"]}
        ahora = {(r["archivo"], h["hoja"]): h["resultado"] for r in archivos for h in r["hojas"]}
        peor = sorted(k for k, v in antes.items() if v == "cuadra" and ahora.get(k) != "cuadra")
        mejor = sum(1 for k, v in ahora.items() if v == "cuadra" and antes.get(k) != "cuadra")
        print(f"\nContra el censo anterior: {mejor} hojas nuevas que cuadran, {len(peor)} que cuadraban y ya no")
        for arch, hoja in peor[:40]:
            print(f"  RETROCESO  {arch} / {hoja}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"clientes": res, "archivos": archivos}, f, ensure_ascii=False)
    if a.salida:
        import openpyxl
        wb = openpyxl.Workbook()
        h = wb.active
        h.title = "Clientes"
        h.append(["Cliente", "Trae modelo", "Veredicto", "Crudo que trae y resultado del lector"])
        for c in sorted(res, key=str.upper):
            v = res[c]
            h.append([c, "sí" if v["modelo"] else "no", v["veredicto"],
                      "; ".join(f"{FAMILIAS[f]} ({', '.join(f'{k} {n}' for k, n in d.items())})" for f, d in v["familias"].items())])
        h = wb.create_sheet("Archivos")
        h.append(["Cliente", "Archivo", "Qué es", "Hojas", "MB", "Nota"])
        for r in archivos:
            h.append([r["cliente"], r["archivo"], papel(r), len(r["hojas"]), round(r["bytes"] / 1e6, 2), r["error"]])
        h = wb.create_sheet("Hojas")
        h.append(["Cliente", "Archivo", "Hoja", "Filas", "Formato", "Resultado del lector", "Detalle"])
        for r in archivos:
            for x in r["hojas"]:
                if x["familia"] != "vacia":
                    h.append([r["cliente"], r["archivo"], x["hoja"], x["filas"], FAMILIAS[x["familia"]], x["resultado"], x["detalle"]])
        for hoja in wb.worksheets:
            for col, ancho in zip("ABCDEFG", (26, 50, 30, 10, 44, 22, 90)):
                hoja.column_dimensions[col].width = ancho
            hoja.freeze_panes = "A2"
        wb.save(a.salida)
        print(f"\nDetalle guardado en {a.salida}")


if __name__ == "__main__":
    main()
