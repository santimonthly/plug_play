"""Armado del Input del modelo a partir de la balanza (ADD de la ruta Financiero).

Regla del modelo: Estado de Resultados a nivel de la cuenta más baja, con el
movimiento del mes; Balance con el saldo final, al nivel que use el cliente.
El mapa del cliente (cuenta -> sección, categoría, segmento) lo aprueba una
persona; aquí solo se aplica. Lo que no tiene mapa se propone por reglas y se
marca para revisión.
"""
import json
from balanza import plano, tolerancia as balanza_tolerancia
from proponer import proponer, POR_DEFINIR

SECCIONES = ["Ingreso", "Costo", "Gasto", "Otras Cuentas", "Activo", "Pasivo y Capital"]
ER = SECCIONES[:4]
MAX_CONCEPTOS = 9   # renglones de detalle por categoría en la pestaña Cálculos


def cargar_mapa(ruta):
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def armar(cuentas, mapa=None):
    mapa = mapa or {}
    asignadas = mapa.get("cuentas", {})
    nivel_bg = mapa.get("nivel_balance", 1)        # 1 = cuenta de mayor; "hoja" = cuenta más baja
    por_codigo = {c["codigo"]: c for c in cuentas}
    def entra_por_regla(c):
        if c["tipo"] == "resultados":
            return c["hoja"]
        if c["tipo"] == "balance":
            return c["hoja"] if nivel_bg == "hoja" else c["nivel"] == nivel_bg
        return False
    def familia(c):                                  # la cuenta, sus ancestros y sus descendientes
        f, p = {c["codigo"]}, c["padre"]
        while p:
            f.add(p)
            p = por_codigo[p]["padre"]
        return f | {x["codigo"] for x in cuentas if x["seg"][:len(c["seg"])] == c["seg"]}
    # una cuenta que el mapa nombra a otro nivel (o que es de orden) entra tal cual y desplaza a su familia
    forzadas = [por_codigo[k] for k in asignadas if k in por_codigo and not entra_por_regla(por_codigo[k])]
    desplazadas = set().union(*[familia(c) for c in forzadas]) - {c["codigo"] for c in forzadas} if forzadas else set()
    # si el mapa nombra también a la cuenta de arriba, las dos entran: la de arriba ya sin lo de la subcuenta
    aparte = {}
    for c in forzadas:
        p = c["padre"]
        while p:
            if p in asignadas and entra_por_regla(por_codigo[p]):
                desplazadas.discard(p)
                aparte.setdefault(p, []).append(c)
                break
            p = por_codigo[p]["padre"]
    renglones = []
    for c in cuentas:
        if c["codigo"] in desplazadas or not (entra_por_regla(c) or c in forzadas):
            continue
        if c["codigo"] in aparte:
            c = {**c, "saldo_deudor": c["saldo_deudor"] - sum(x["saldo_deudor"] for x in aparte[c["codigo"]]),
                 "resultado_mes": c["resultado_mes"] - sum(x["resultado_mes"] for x in aparte[c["codigo"]])}
        valor = c["resultado_mes"] if c["tipo"] == "resultados" else None
        m = asignadas.get(c["codigo"])
        if m:
            seccion, categoria = m["seccion"], m["categoria"]
            origen = "ia" if mapa.get("estado") == "propuesto" else "mapa"   # propuesto por IA: falta que lo apruebe una persona
        else:
            ancestros, p = [], c["padre"]
            while p:
                ancestros.insert(0, por_codigo[p])
                p = por_codigo[p]["padre"]
            seccion, categoria = proponer(c, ancestros)
            origen = "propuesta"
        if seccion in ER and c["tipo"] != "resultados":
            valor = c["resultado_mes"]
        elif seccion not in ER:
            valor = c["saldo_deudor"] if seccion == "Activo" else -c["saldo_deudor"]
        renglones.append({"seccion": seccion, "codigo": c["codigo"], "nombre": c["nombre"], "categoria": categoria,
                          "segmento": (m or {}).get("segmento"), "concepto": (m or {}).get("concepto"),
                          "valor": valor, "origen": origen})
    for a in mapa.get("ajustes", []):               # limpiezas fijas que el analista ya aprobó
        renglones.append({"seccion": a["seccion"], "codigo": None, "nombre": a["nombre"], "categoria": a["categoria"],
                          "segmento": None, "concepto": None, "valor": a["valor"], "origen": "ajuste"})
    tot = totales(renglones)
    acumulado = tot["Activo"] - tot["Pasivo y Capital"]   # el renglón que cuadra el balance
    renglones.append({"seccion": "Pasivo y Capital", "codigo": None, "nombre": "Utilidades acumuladas",
                      "categoria": "Utilidades Retenidas", "segmento": None, "concepto": None,
                      "valor": acumulado, "origen": "calculado"})
    return renglones


def totales(renglones):
    t = {s: 0.0 for s in SECCIONES}
    for r in renglones:
        t[r["seccion"]] += r["valor"]
    t["Utilidad bruta"] = t["Ingreso"] + t["Costo"]
    t["EBITDA"] = t["Utilidad bruta"] + t["Gasto"]
    t["Utilidad neta"] = t["EBITDA"] + t["Otras Cuentas"]
    return t


def por_categoria(renglones):
    t, nombre = {}, {}
    for r in renglones:
        k = (r["seccion"], plano(r["categoria"]))       # "Utilidades retenidas" y "Utilidades Retenidas" son la misma
        nombre.setdefault(k, r["categoria"])
        t[k] = t.get(k, 0.0) + r["valor"]
    return {(s, nombre[(s, c)]): v for (s, c), v in t.items()}


def revisar(cuentas, renglones):
    """Revisiones del Input armado. Devuelve lista de (nombre, ok, detalle)."""
    t = totales(renglones)
    r = []
    tol = balanza_tolerancia(cuentas)
    mayores = [c for c in cuentas if not c["padre"]]
    mes = sum(c["resultado_mes"] for c in mayores if c["tipo"] == "resultados")
    r.append(("Utilidad neta = movimiento de las cuentas de resultados", abs(t["Utilidad neta"] - mes) < tol,
              f"armado {t['Utilidad neta']:,.0f} / balanza {mes:,.0f}"))
    acum_balanza = -sum(c["saldo_deudor"] for c in mayores if c["tipo"] == "resultados")
    acum = next(x["valor"] for x in renglones if x["origen"] == "calculado")
    ajustes = sum(x["valor"] * (1 if x["seccion"] == "Activo" else -1) for x in renglones
                  if x["origen"] == "ajuste" and x["seccion"] in ("Activo", "Pasivo y Capital"))
    r.append(("Utilidades acumuladas = resultado acumulado de la balanza", abs(acum - ajustes - acum_balanza) < tol,
              f"renglón {acum:,.0f} / balanza {acum_balanza:,.0f}" + (f" / ajustes {ajustes:,.0f}" if ajustes else "")))
    r.append(("Activo = Pasivo + Capital", abs(t["Activo"] - t["Pasivo y Capital"]) < 1,
              f"{t['Activo']:,.0f} / {t['Pasivo y Capital']:,.0f}"))
    usadas = {x["codigo"] for x in renglones}
    orden = sum(c["saldo_deudor"] for c in mayores if c["tipo"] == "orden")
    fuera = orden - sum(c["saldo_deudor"] for c in cuentas if c["tipo"] == "orden" and c["codigo"] in usadas)
    r.append(("Las cuentas de orden suman cero o están ubicadas", abs(fuera) < 1,
              "sin saldo neto fuera del balance" if abs(fuera) < 1 else
              f"saldo neto de {fuera:,.0f} en cuentas de orden que no está en el balance: alguien debe decidir dónde va"))
    sin = [x for x in renglones if x["origen"] == "propuesta"]
    por_def = [x for x in sin if x["categoria"] == POR_DEFINIR]
    de_ia = [x for x in renglones if x["origen"] == "ia"]
    partes = ([f"{len(de_ia)} cuentas con categoría propuesta por IA, sin aprobar"] if de_ia else []) + \
             ([f"{len(sin)} cuentas sin mapa ({len(por_def)} sin categoría, {len(sin) - len(por_def)} con propuesta por reglas)"] if sin else [])
    r.append(("Todas las cuentas tienen categoría aprobada", not sin and not de_ia, "; ".join(partes) or "todas vienen del mapa"))
    conceptos = {}
    for x in renglones:
        if x["seccion"] in ER[:3] and x["concepto"]:
            conceptos.setdefault((x["seccion"], x["categoria"]), set()).add(x["concepto"])
    pasados = [f"{c} ({len(v)})" for (_, c), v in conceptos.items() if len(v) > MAX_CONCEPTOS]
    r.append((f"Máximo {MAX_CONCEPTOS} conceptos por categoría", not pasados, "; ".join(pasados) or "dentro del tope"))
    return r
