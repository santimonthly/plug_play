"""Estados por mes con código de cuenta, en dos archivos: el balance (saldo al cierre de cada mes, con DEBE y HABER entre
un mes y otro) y el estado de resultados (un mes por columna), una hoja por año. El catálogo no usa separadores: la
jerarquía va por prefijo (11 > 1101 > 11011; 61 > 6101 > 610101). De los dos sale la balanza de cualquier mes."""
import os
import re

from balanza import numero, plano
from estados_mes import MESES

DE_PERIODO = re.compile(r"^PERIODO GANANCIAS|^UTILIDAD DEL (PERIODO|EJERCICIO)|^RESULTADO DEL (PERIODO|EJERCICIO)")


def _codigo(celda):
    t = re.sub(r"\.0$", "", str(celda if celda is not None else "").strip())
    return t if re.fullmatch(r"\d{2,8}", t) else None


def _fecha(celda):
    if hasattr(celda, "year") and hasattr(celda, "month"):
        return f"{celda.year}-{celda.month:02d}"
    m = re.match(r"^(20\d{2})-(\d{2})-\d{2}", str(celda if celda is not None else "").strip())
    return f"{m.group(1)}-{m.group(2)}" if m else None


def leer_hoja(filas, nombre=""):
    """{'tipo': 'balance' | 'resultados', 'meses': ['AAAA-MM'], 'cuentas': {codigo: {'nombre', 'v': {mes: importe}}},
    'periodo': {mes: resultado del año que el balance trae dentro del capital}} o None si la hoja no es de estas."""
    cols, i_enc, tipo = {}, None, None
    for i, f in enumerate(filas[:8]):
        fechas = {}
        for j, c in enumerate(f):
            m = _fecha(c)
            if m and m not in fechas:
                fechas[m] = j
        rotulos = [plano(c).strip() for c in f]
        if len(fechas) >= 3 and "DEBE" in rotulos and "HABER" in rotulos:
            cols, i_enc, tipo = fechas, i, "balance"
            break
        anio = next((int(a) for c in f[:3] for a in re.findall(r"A[NÑ]O (20\d{2})", plano(c).replace("ANO", "AÑO"))), None)
        nombres = {}
        for j, c in enumerate(f):
            if rotulos[j] in MESES and rotulos[j] not in nombres:
                nombres[rotulos[j]] = j
        if anio and len(nombres) >= 3:
            cols, i_enc, tipo = {f"{anio}-{MESES[n]:02d}": j for n, j in nombres.items()}, i, "resultados"
            break
    if not cols:
        return None
    cuentas, periodo, incompletas = {}, {}, []
    for f in filas[i_enc + 1:]:
        cod = _codigo(f[0]) if f else None
        v = {m: (numero(f[j]) or 0.0) if j < len(f) and str(f[j] if f[j] is not None else "").strip() else 0.0 for m, j in cols.items()}
        if cod is None:
            if tipo == "balance" and f and DE_PERIODO.match(plano(f[0]).strip()):
                periodo = v
            continue
        nombre_c = str(f[1]).strip() if len(f) > 1 and f[1] is not None else ""
        if tipo == "resultados" and len(cod) <= 2 and re.match(r"^(TOTAL|UTILIDAD|PERDIDA)\b", plano(nombre_c)):
            continue                                  # "71 Total (Gastos) Ingresos", "81 Utilidad Neta": sumas del estado, no cuentas
        if cod in cuentas:                            # el título y, más abajo, su total: vale el que trae importes
            if not any(cuentas[cod]["v"].values()):
                cuentas[cod]["v"] = v
            continue
        cuentas[cod] = {"nombre": nombre_c, "v": v}
    if tipo == "balance":
        if sum(1 for k in cuentas if k[0] in "123") < 10:
            return None
        cuentas = {k: c for k, c in cuentas.items() if k[0] in "123"}
    else:
        if sum(1 for k in cuentas if k[0] in "45678") < 10:
            return None
        cuentas = {k: c for k, c in cuentas.items() if k[0] in "45678"}
        # la cuenta manda sobre su detalle: si las subcuentas no suman lo que ella dice, el detalle viene incompleto y se
        # toma la cuenta sola (Gastos Financieros -225,639 con una sola subcuenta de 4,478)
        for k in sorted(cuentas, key=len):
            if k not in cuentas:
                continue
            debajo = [o for o in cuentas if o != k and o.startswith(k)]
            suyas = [o for o in debajo if not any(x != o and x.startswith(o) for x in debajo)]
            if suyas and any(abs(cuentas[k]["v"][m]) >= 0.005 for m in cols) \
                    and any(abs(cuentas[k]["v"][m] - sum(cuentas[o]["v"][m] for o in suyas)) >= 1 for m in cols):
                # solo si la cuenta de arriba sí suma con ella: así se sabe que el dato bueno es el suyo
                incompletas.append(k)
                for o in debajo:
                    del cuentas[o]
    meses = sorted(cols)
    while len(meses) > 1 and not any(abs(c["v"][meses[-1]]) >= 0.005 for c in cuentas.values()):
        meses.pop()                                   # meses del año que todavía no llegan
    return {"tipo": tipo, "meses": meses, "cuentas": cuentas, "periodo": periodo, "incompletas": incompletas}


def hojas_de(cuentas):
    """Códigos de último nivel: los que no son prefijo de otro."""
    todos = sorted(cuentas)
    return [k for i, k in enumerate(todos) if not (i + 1 < len(todos) and todos[i + 1].startswith(k))]


def _de_un_archivo(ruta):
    import censo
    salida = []
    for nombre, filas in censo.libro(ruta):
        e = leer_hoja(filas, nombre)
        if e:
            salida.append({**e, "hoja": nombre, "archivo": os.path.basename(ruta)})
    return salida


def juntar(ruta):
    """(cuentas, meses, notas, periodo): el balance y los resultados de todos los años, del archivo y de los demás Excel de
    su carpeta. Balance como viene (activo, pasivo y capital en positivo); resultados con el ingreso en positivo."""
    todos = _de_un_archivo(ruta)
    if not todos:
        raise ValueError("No encontré un balance ni un estado de resultados por mes con código de cuenta.")
    carpeta = os.path.dirname(os.path.abspath(ruta))
    for otro in sorted(os.listdir(carpeta)):
        if otro.startswith(("~", ".")) or not otro.lower().endswith((".xlsx", ".xlsm", ".xls")) or otro == os.path.basename(ruta):
            continue
        try:
            todos += _de_un_archivo(os.path.join(carpeta, otro))
        except Exception:
            continue
    cuentas, periodo, notas, meses_de = {}, {}, [], {"balance": set(), "resultados": set()}
    # si dos hojas traen el mismo mes de resultados, vale la que da el resultado que el balance trae en el capital
    del_balance = {}
    for e in todos:
        if e["tipo"] == "balance":
            for m in e["meses"]:
                del_balance.setdefault(m, e["periodo"].get(m))

    def aciertos(e):
        if e["tipo"] != "resultados":
            return 0
        hojas, n = hojas_de(e["cuentas"]), 0
        for m in e["meses"]:
            acum = sum(e["cuentas"][k]["v"][x] for k in hojas for x in e["meses"] if x <= m)
            n += del_balance.get(m) is not None and abs(acum - del_balance[m]) < 1
        return n
    todos = sorted(todos, key=lambda e: -aciertos(e))
    for e in todos:
        nuevos = [m for m in e["meses"] if m not in meses_de[e["tipo"]]]
        if not nuevos:
            continue
        meses_de[e["tipo"]] |= set(nuevos)
        notas.append(f"{'Balance' if e['tipo'] == 'balance' else 'Estado de resultados'}: {e['archivo']}, hoja {e['hoja'].strip()}, "
                     f"{len(e['cuentas'])} cuentas, {nuevos[0]} a {nuevos[-1]}.")
        for k, c in e["cuentas"].items():
            d = cuentas.setdefault(k, {"nombre": c["nombre"], "v": {}})
            for m in nuevos:
                d["v"][m] = c["v"][m]
        for m in nuevos:
            if e["tipo"] == "balance":
                periodo[m] = e["periodo"].get(m, 0.0)
    falta = [t for t in ("balance", "resultados") if not meses_de[t]]
    if falta:
        notas.append("OJO falta el " + ("Estado de resultados" if "resultados" in falta else "Balance")
                     + ": con uno solo no se puede comprobar que el balance cuadre.")
        meses = sorted(meses_de["balance"] | meses_de["resultados"])
    else:
        meses = sorted(meses_de["balance"] & meses_de["resultados"])
        if not meses:
            raise ValueError("El balance y el estado de resultados no tienen meses en común.")
    antes = sorted(m for m in meses_de["balance"] if m < meses[0])
    if antes:
        meses = [antes[-1]] + meses                   # el cierre anterior: saldo inicial del primer mes
    for c in cuentas.values():
        for m in meses:
            c["v"].setdefault(m, 0.0)
    if not falta:
        mal = [(m, d) for m, d in revisar(cuentas, meses, periodo) if abs(d) >= 1]
        if mal:
            notas.append(f"OJO en {len(mal)} de {len(meses)} meses el balance no cuadra contra el resultado acumulado: "
                         + ", ".join(f"{m} ({d:,.0f})" for m, d in mal[:6]) + ("…" if len(mal) > 6 else ""))
    return cuentas, meses, notas, periodo


def revisar(cuentas, meses, periodo=None):
    """[(mes, Activo - Pasivo - Capital - resultado acumulado del año)], con las cuentas de último nivel."""
    hojas = hojas_de(cuentas)
    salida = []
    for mes in meses:
        suma = {d: sum(cuentas[k]["v"][mes] for k in hojas if k[0] == d) for d in "123"}
        acumulado = sum(cuentas[k]["v"][m] for k in hojas if k[0] in "45678" for m in meses if m[:4] == mes[:4] and m <= mes)
        if periodo and mes == meses[0] and mes[5:] == "12" and abs(acumulado) < 0.005:
            acumulado = periodo.get(mes, 0.0)         # el cierre anterior: de ese año solo se conoce el resultado que dice el balance
        salida.append((mes, round(suma["1"] - suma["2"] - suma["3"] - acumulado, 2)))
    return salida


def balanza_del_mes(cuentas, meses, mes):
    """Filas (código, nombre, saldo inicial, cargos, abonos, saldo final) con signo deudor. El archivo no trae los cargos y
    abonos de resultados: se pone el neto."""
    if mes not in meses or mes == meses[0] and not any(k[0] in "45678" and abs(c["v"][mes]) >= 0.005 for k, c in cuentas.items()):
        raise ValueError(f"El archivo no trae {mes}. Trae de {meses[0]} a {meses[-1]}.")
    i = meses.index(mes)
    anterior = meses[i - 1] if i else None
    hojas, filas = set(hojas_de(cuentas)), {}
    for k in sorted(cuentas):
        if k not in hojas:
            continue
        c = cuentas[k]
        if k[0] in "123":
            signo = 1 if k[0] == "1" else -1
            si, sf = (signo * c["v"][anterior] if anterior else 0.0), signo * c["v"][mes]
        else:
            si = -sum(c["v"][m] for m in meses if m[:4] == mes[:4] and m < mes)
            sf = si - c["v"][mes]
        filas[k] = [k, c["nombre"], si, max(sf - si, 0.0), max(si - sf, 0.0), sf]
    if anterior and anterior[:4] != mes[:4]:
        # enero: el balance de diciembre trae el resultado del año en un renglón aparte ("Período ganancias"), que no
        # es cuenta. Si lo que falta para cuadrar el saldo inicial es justo ese resultado, entra como capital.
        previo = sum(c["v"][m] for k, c in cuentas.items() if k in hojas and k[0] not in "123" for m in meses if m[:4] == anterior[:4])
        falta_si = -sum(f[2] for f in filas.values())
        sin_er_previo = anterior == meses[0] and not any(abs(c["v"][anterior]) >= 0.005 for k, c in cuentas.items()
                                                         if k in hojas and k[0] not in "123")
        if (abs(previo) >= 1 and abs(falta_si + previo) < max(1.0, 0.0005 * abs(previo))) or (sin_er_previo and abs(falta_si) >= 1):
            falta_sf = -sum(f[5] for f in filas.values())
            filas["3999"] = ["3999", "Resultado del ejercicio anterior (sin cuenta en el balance)", falta_si,
                             max(falta_sf - falta_si, 0.0), max(falta_si - falta_sf, 0.0), falta_sf]
            hojas.add("3999")
    for k in sorted(cuentas):                         # las de mayor, como suma de las suyas
        if k not in hojas:
            suyas = [filas[o] for o in hojas if o.startswith(k)]
            filas[k] = [k, cuentas[k]["nombre"]] + [sum(f[j] for f in suyas) for j in (2, 3, 4, 5)]
    return [[f[0], f[1]] + [round(x, 2) for x in f[2:]] for _, f in sorted(filas.items())]
