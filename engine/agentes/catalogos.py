"""Cambio de catálogo de cuentas: liga las cuentas del catálogo nuevo con las del anterior.

Cuando un cliente cambia de sistema o de catálogo a mitad del periodo, el mes nuevo llega con
otros códigos. Para que ese mes siga a los anteriores (saldos iniciales, acumulados del año y el
mapa de categorías que ya aprobó el analista) hace falta decir qué cuenta nueva es cuál de las
de antes. Aquí se propone esa tabla; una persona la revisa y la aprueba.

  python3 catalogos.py datos/Geo_Balanzas_CONS.csv                                   # propone y enseña
  python3 catalogos.py datos/Geo_Balanzas_CONS.csv --salida equivalencias/geo.json   # y la guarda
  python3 financiero.py datos/Geo_Balanzas_CONS.csv --mes 2025-08 --equivalencias equivalencias/geo.json

De dónde sale cada equivalencia propuesta:
  renglón  el archivo trae la cuenta nueva en el mismo renglón que la anterior (así lo acomodó quien lo armó)
  nombre   se llaman igual
  parecido el nombre se parece; hay que confirmarla
Lo que no se parece a nada queda sin equivalencia y entra como cuenta nueva.
"""
import argparse, json, os, re, sys
import balanza, formatos
from balanza import plano

RELLENO = {"DE", "DEL", "LA", "EL", "LOS", "LAS", "Y", "A", "AL", "POR", "EN", "S", "O", "PARA", "SOBRE", "CON",
           "OTRO", "OTROS", "OTRA", "OTRAS", "GASTO", "GASTOS"}      # palabras que no distinguen una cuenta de otra
IGUALES = {"IMSS": "IMSS", "MANTTO": "MANTENIMIENTO", "OFNA": "OFICINA", "EQ": "EQUIPO", "ART": "ARTICULO",
           "TELEFONO": "TELEFONO", "BANCO": "BANCO", "ALIMENTO": "ALIMENTACION"}


def palabras(nombre):
    t = re.sub(r"^\d{3}\s+", "", plano(nombre)).replace("I.M.S.S", "IMSS")
    salida = set()
    for p in re.split(r"[^A-Z0-9]+", t):
        if not p or p in RELLENO or p.isdigit():
            continue
        if len(p) > 4 and p.endswith("ES") and p[-3] not in "AEIOU":
            p = p[:-2]                                   # DEUDORES -> DEUDOR
        elif len(p) > 3 and p.endswith("S"):
            p = p[:-1]                                   # BANCOS -> BANCO
        salida.add(IGUALES.get(p, p))
    return salida


def _es_balance(codigo):
    return balanza.tipo_de(balanza.segmentos(codigo)[0]) == "balance"


def proponer(viejas, cambio):
    """viejas: {codigo: nombre} del catálogo anterior. cambio: lo que da formatos.cambio_de_catalogo.
    Devuelve {codigo nuevo: {'nombre', 'anterior', 'nombre_anterior', 'por', 'nota'}}."""
    pal = {k: palabras(n) for k, n in viejas.items()}
    salida = {}
    for nuevo, c in cambio["cuentas"].items():
        mias, bg = palabras(c["nombre"]), _es_balance(nuevo)
        anterior, por, nota = None, None, None
        mismo_tipo = [k for k in viejas if _es_balance(k) == bg and k[0] == nuevo[0] or (not bg and not _es_balance(k))]
        iguales = sorted(k for k in mismo_tipo if pal[k] == mias)
        renglon = c.get("renglon_de")
        if bg and renglon in viejas and _es_balance(renglon) and renglon[0] == nuevo[0]:
            anterior, por = renglon, "renglón"           # en el balance, el acomodo del archivo es la decisión de quien lo armó
        elif iguales:
            anterior, por = iguales[0], "nombre"
            if len(iguales) > 1:
                nota = f"hay {len(iguales)} cuentas anteriores con ese nombre ({', '.join(iguales)}): el catálogo nuevo las junta"
        elif renglon in viejas and not _es_balance(renglon) and mias & pal[renglon]:
            anterior, por = renglon, "renglón"           # en resultados el acomodo solo cuenta si además comparten nombre
        elif mias:
            def parecido(k):
                comunes = mias & pal[k]
                return len(comunes) / len(mias | pal[k]) if comunes and (mias <= pal[k] or pal[k] <= mias) else 0
            mejor = max(sorted(mismo_tipo), key=parecido, default=None)
            if mejor and parecido(mejor) >= 0.5:
                anterior, por = mejor, "parecido"
        salida[nuevo] = {"nombre": c["nombre"], "anterior": anterior, "nombre_anterior": viejas.get(anterior), "por": por, "nota": nota}
    return salida


def cuadre(cuentas, meses, cambio):
    """¿Cuadra el mes del catálogo nuevo? Devuelve (ok, texto). Activo - Pasivo - Capital debe ser el
    resultado acumulado del año: lo de los meses anteriores más el del mes nuevo."""
    v = cambio["cuentas"]
    activo = sum(c["valor"] for k, c in v.items() if k[0] == "1")
    pasivo = sum(c["valor"] for k, c in v.items() if k[0] == "2")
    capital = sum(c["valor"] for k, c in v.items() if k[0] == "3")
    del_mes = sum(c["valor"] for k, c in v.items() if not _es_balance(k))
    año = cambio["mes"][:4]
    previo = sum(c["v"][m] for k, c in cuentas.items() if not _es_balance(k) for m in meses if m[:4] == año)
    falta = (activo - pasivo - capital) - (previo + del_mes)
    texto = (f"Activo {activo:,.0f} − Pasivo {pasivo:,.0f} − Capital {capital:,.0f} = {activo - pasivo - capital:,.0f}; "
             f"resultado acumulado de {año} = {previo + del_mes:,.0f} ({previo:,.0f} hasta {meses[-1]} más {del_mes:,.0f} del mes)")
    return abs(falta) < max(1.0, 0.5 * len(cuentas)), texto + ("" if abs(falta) < 1 else f". Diferencia: {falta:,.0f}"), falta


def saltos(cuentas, meses, cambio, eq):
    """Cuentas de balance cuyo saldo cambia de signo o desaparece al pasar de catálogo: pistas de por qué no cuadra."""
    pistas = []
    for nuevo, c in cambio["cuentas"].items():
        viejo = eq[nuevo]["anterior"]
        if not _es_balance(nuevo):
            continue
        if viejo and viejo in cuentas:
            antes = cuentas[viejo]["v"][meses[-1]]
            if abs(antes) >= 1 and abs(antes + c["valor"]) < max(1, 0.001 * abs(antes)):
                pistas.append(f"{nuevo} {c['nombre']}: en {meses[-1]} era {antes:,.0f} ({viejo}) y ahora viene como {c['valor']:,.0f}: "
                              f"mismo importe con el signo contrario")
            elif abs(antes) < 1 and abs(c["valor"]) >= 1000:
                pistas.append(f"{nuevo} {c['nombre']}: {c['valor']:,.0f}; su cuenta anterior ({viejo} {cuentas[viejo]['nombre']}) estaba en ceros")
        elif abs(c["valor"]) >= 1:
            pistas.append(f"{nuevo} {c['nombre']}: {c['valor']:,.0f}, cuenta que no existía en el catálogo anterior")
    usadas = {e["anterior"] for e in eq.values() if e["anterior"]}
    for k, c in cuentas.items():
        if _es_balance(k) and k not in usadas and abs(c["v"][meses[-1]]) >= 1:
            pistas.append(f"{k} {c['nombre']}: tenía {c['v'][meses[-1]]:,.0f} en {meses[-1]} y ninguna cuenta nueva la continúa")
    return pistas


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("crudo")
    p.add_argument("--salida", help="guarda aquí la tabla propuesta, para revisarla y aprobarla")
    p.add_argument("--cliente", default="")
    a = p.parse_args()
    if not os.path.exists(a.crudo):
        sys.exit(f"No encuentro el archivo: {a.crudo}")
    if formatos.hoja_de_crudo(a.crudo)[1] != "balanzas_por_mes":
        sys.exit("Por ahora solo reconozco cambios de catálogo en archivos con un mes por columna.")
    cuentas, meses, _, _, cambio = formatos._por_mes(a.crudo)
    if not cambio:
        sys.exit("Este archivo no trae ningún mes en otro catálogo.")
    eq = proponer({k: c["nombre"] for k, c in cuentas.items()}, cambio)
    print(f"{cambio['mes']} viene en otro catálogo: {len(eq)} cuentas nuevas contra {len(cuentas)} del anterior.\n")
    for por, titulo in (("renglón", "Por el acomodo del archivo"), ("nombre", "Se llaman igual"), ("parecido", "Se parecen: confirmar"),
                        (None, "Sin equivalencia: entran como cuentas nuevas")):
        grupo = [(k, e) for k, e in eq.items() if e["por"] == por]
        print(f"{titulo} ({len(grupo)})")
        for k, e in grupo:
            destino = f"→ {e['anterior']} {e['nombre_anterior']}" if e["anterior"] else f"{cambio['cuentas'][k]['valor']:>14,.0f}"
            print(f"  {k:10} {e['nombre'][:42]:43}{destino}" + (f"\n{'':13}{e['nota']}" if e["nota"] else ""))
        print()
    ok, texto, _ = cuadre(cuentas, meses, cambio)
    print(f"{'OK  ' if ok else 'OJO '} ¿Cuadra {cambio['mes']}? {texto}")
    if not ok:
        print("     Mientras no cuadre, el agente no arma el balance de ese mes. Pistas:")
        for pista in saltos(cuentas, meses, cambio, eq):
            print(f"     · {pista}")
    if a.salida:
        os.makedirs(os.path.dirname(a.salida) or ".", exist_ok=True)
        with open(a.salida, "w", encoding="utf-8") as f:
            json.dump({"cliente": a.cliente, "mes": cambio["mes"], "estado": "propuesto", "equivalencias": eq}, f, ensure_ascii=False, indent=1)
        print(f"\nGuardado en {a.salida} como propuesta. Para corregir una equivalencia, cambia su \"anterior\" en ese archivo; "
              f"cuando esté revisada, cambia \"estado\" a \"aprobado\".")


if __name__ == "__main__":
    main()
