"""Alta de cliente: la IA propone las categorías de la empresa y a cuál va cada cuenta.

Usa el agente de Alta de Monthly (`agentes/categorizar.py`): la IA define hasta 5 categorías por bloque de
Ingreso, Costo y Gasto, igual que en los modelos de los analistas, siguiendo sus precedentes (`agentes/ejemplos`).
El código valida la respuesta (categoría válida, sección coherente con el tipo de cuenta, depreciación en Otras
Cuentas...). Nadie aprueba el mapa antes de usarlo, así que:

  * Lo que la IA no contestó o contestó mal va a una categoría segura y queda MARCADO para auditoría:
    resultados → Otras Cuentas › Otros Ingresos/Gastos (debajo del EBITDA, no lo distorsiona);
    balance → la categoría que dan las reglas.
  * Sin IA (sin ANTHROPIC_API_KEY o si falla), se usa el mapeo por reglas del motor con el catálogo fijo, y las
    cuentas dudosas quedan marcadas igual.

Nada de esto bloquea el modelo: las marcas son para la revisión posterior de un analista.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys

from .catalog import BS_CATEGORIES, CATEGORY_TO_SECTION, PL_CATEGORIES
from .lector import AGENTES
from .trial_balance import TrialBalance

if str(AGENTES) not in sys.path:
    sys.path.insert(0, str(AGENTES))

import balanza  # noqa: E402
import categorizar  # noqa: E402
import proponer as reglas  # noqa: E402

log = logging.getLogger("alta")

CATEGORIA_SEGURA = "Otros Ingresos/Gastos"
SECCION_PLUG = {"Ingreso": "Ingreso", "Costo": "Costo", "Gasto": "Gasto", "Otras Cuentas": "Otras"}
BS_TODAS = [c for cats in BS_CATEGORIES.values() for c in cats]
OTRAS_TODAS = [c for c, _ in PL_CATEGORIES["Otras"]]


def ia_disponible() -> bool:
    # el agente toma Vertex si PROVEEDOR no está definido; aquí, con la llave de Anthropic y sin PROVEEDOR, va directo
    if not os.getenv("PROVEEDOR") and os.getenv("ANTHROPIC_API_KEY"):
        os.environ["PROVEEDOR"] = "anthropic"
    if os.getenv("PROVEEDOR", "") == "vertex":
        return bool(os.getenv("GCP_PROYECTO"))
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def _oficial(nombre: str, lista: list[str]) -> str | None:
    p = balanza.plano(nombre or "")
    return next((c for c in lista if balanza.plano(c) == p), None)


def _sin_sufijo(cod: str) -> str:
    return re.sub(r"( \(\d+\)|-PROPIA)$", "", cod)


def cuentas_para_ia(tb: TrialBalance, cuentas_ultimo_mes: list[dict] | None) -> list[dict]:
    """Las cuentas del último mes como las lee la balanza (con su jerarquía), más las que se movieron en otros
    meses y no aparecen en el último, para que la IA las clasifique todas."""
    cuentas = [dict(c) for c in (cuentas_ultimo_mes or [])]
    vistas = {c["codigo"] for c in cuentas}
    ultimo = tb.months[-1]
    for a in tb.accounts:
        cod = _sin_sufijo(a.code)
        if cod in vistas or a.kind != "resultados":
            # del balance basta con las cuentas mayores del último mes: las subcuentas de otros meses heredan su mapeo
            continue
        vistas.add(cod)
        tipo = "resultados" if a.kind == "resultados" else "orden" if a.kind == "orden" else "balance"
        mov = sum(a.net.values()) if tipo == "resultados" else a.net[ultimo]
        cuentas.append({"codigo": cod, "nombre": a.name, "seg": balanza.segmentos(cod), "sangria": 0, "nivel": 1,
                        "padre": None, "hoja": True, "mayor": cod, "tipo": tipo,
                        "naturaleza": "D" if a.kind in ("activo", "resultados") else "A",
                        "si": a.opening, "cargos": max(mov, 0.0), "abonos": max(-mov, 0.0), "sf": a.closing[ultimo],
                        "saldo_deudor": a.closing[ultimo], "resultado_mes": -mov})
    return cuentas


def proponer_mapeo(tb: TrialBalance, cuentas_ultimo_mes: list[dict] | None, empresa: dict,
                   reglas_motor=None) -> tuple[list[dict], dict]:
    """Devuelve (mapeo en el formato del motor, información del alta).

    reglas_motor: función tb -> mapeo con el catálogo fijo (mapping.suggest_mapping), para cuando no hay IA."""
    info = {"metodo": "ia", "categorias": [], "notas": [], "avisos": [], "uso": {}}
    cuentas_ultimo_mes = cuentas_para_ia(tb, cuentas_ultimo_mes)
    mapa = None
    if ia_disponible() and cuentas_ultimo_mes:
        try:
            mapa, avisos, uso = asyncio.run(_con_ia(cuentas_ultimo_mes, empresa))
            info.update(avisos=avisos, uso=uso, notas=mapa.get("notas", []), modelo=mapa.get("modelo"))
        except Exception as e:  # el alta nunca tumba el proceso: se sigue con reglas
            import traceback
            log.warning("la IA del alta falló: %r", e)
            info["avisos"].append(f"La IA no respondió ({type(e).__name__}: {str(e)[:200]}); se usaron las reglas.")
            info["error_ia"] = traceback.format_exc()[-3000:]
            mapa = None
    if mapa is None:
        info["metodo"] = "reglas"
        if reglas_motor is None:
            raise RuntimeError("Sin IA y sin reglas del motor no hay con qué mapear.")
        mapeo = reglas_motor(tb)
        por_codigo = {c["codigo"]: c for c in cuentas_ultimo_mes}
        if not _catalogo_sat(tb):
            # las reglas del motor leen el código agrupador del SAT (401 ventas, 501 costo, 601 gasto...). Con otro
            # catálogo (5100 ventas, 6100 costo...) se equivocan de sección; se usan las del agente, que leen el nombre
            info["avisos"].append("El catálogo de cuentas no sigue el código agrupador del SAT: se clasificó por los "
                                  "nombres de las cuentas y de sus cuentas mayores.")
            for m in mapeo:
                _por_nombre(m, por_codigo.get(_sin_sufijo(m["code"])), por_codigo)
            info["categorias"] = [{"section": s, "category": c, "segment": seg} for s, cats in PL_CATEGORIES.items()
                                  for c, seg in cats]
            return mapeo, info
        for m in mapeo:
            m["flagged"] = bool(m.get("needs_review"))
            m["flag_reason"] = "confianza baja de las reglas" if m["flagged"] else ""
            m["needs_review"] = False
            if m["flagged"]:
                _con_reglas_del_agente(m, por_codigo.get(_sin_sufijo(m["code"])), por_codigo)
        info["categorias"] = [{"section": s, "category": c, "segment": seg} for s, cats in PL_CATEGORIES.items()
                              for c, seg in cats]
        return mapeo, info
    return _a_formato_motor(tb, cuentas_ultimo_mes, mapa, info)


async def _con_ia(cuentas, empresa):
    claude = categorizar.crear_cliente()
    ejemplos = categorizar.cargar_ejemplos(str(AGENTES / "ejemplos"), excepto=empresa.get("name", ""))
    giro = " · ".join(x for x in (empresa.get("industry"), empresa.get("activity"), empresa.get("description")) if x)
    uso: dict = {}
    mapa, avisos = await categorizar.proponer_mapa(cuentas, empresa.get("name") or "Cliente", giro, 1, claude, ejemplos, uso)
    return mapa, avisos, uso


def _a_formato_motor(tb: TrialBalance, cuentas_ultimo_mes, mapa: dict, info: dict) -> tuple[list[dict], dict]:
    asignadas = mapa.get("cuentas", {})
    padres = getattr(tb, "parents", {}) or {}
    por_codigo = {c["codigo"]: c for c in cuentas_ultimo_mes}
    categorias = [{"section": SECCION_PLUG[c["seccion"]], "category": c["nombre"], "segment": f"{c['seccion']}_{c['segmento']}"}
                  for c in sorted(mapa.get("categorias", []), key=lambda c: (c["seccion"], c.get("segmento") or 0))]
    categorias += [{"section": "Otras", "category": c, "segment": seg} for c, seg in PL_CATEGORIES["Otras"]]
    info["categorias"] = categorias
    propias = {c["category"] for c in categorias}
    out = []
    for a in tb.accounts:
        cod = _sin_sufijo(a.code)
        m, de = asignadas.get(cod), cod
        p = padres.get(cod)
        while m is None and p:                     # hereda de la cuenta mayor (el balance se mapea a ese nivel)
            m, de = asignadas.get(p), p
            p = padres.get(p)
        total = sum(a.net.values())
        item = {"code": a.code, "name": a.name, "kind": a.kind, "total": round(total, 2), "confirmed": False,
                "needs_review": False, "candidates": [], "flagged": False, "flag_reason": ""}
        if m:
            sec, cat = m["seccion"], m["categoria"]
            if sec in SECCION_PLUG:
                if sec == "Otras Cuentas":
                    cat = _oficial(cat, OTRAS_TODAS) or CATEGORIA_SEGURA
                elif cat not in propias:
                    m = None
                if m:
                    item.update(section=SECCION_PLUG[sec], category=cat,
                                segment=next((c["segment"] for c in categorias if c["category"] == cat), ""),
                                concept=m.get("concepto") or a.name, confidence=0.9 if de == cod else 0.85,
                                source="ia", reason=f"Alta de cliente (IA){'' if de == cod else f', heredado de {de}'}")
            else:
                oficial = _oficial(cat, BS_TODAS)
                if oficial:
                    item.update(section=CATEGORY_TO_SECTION[oficial], category=oficial, segment="", concept="",
                                confidence=0.9 if de == cod else 0.85, source="ia",
                                reason=f"Alta de cliente (IA){'' if de == cod else f', heredado de {de}'}")
                else:
                    m = None
        if not m:
            item.update(_segura(a, por_codigo.get(cod)))
        out.append(item)
    marcadas = sum(1 for x in out if x["flagged"])
    info["marcadas"] = marcadas
    return out, info


SAT = re.compile(r"^[1-8]\d{2}([.\-]\d{2}){1,3}$")


def _catalogo_sat(tb: TrialBalance) -> bool:
    """¿Los códigos siguen el código agrupador del SAT (401.01.01, 601.84)? Basta con que la mayoría lo parezca."""
    cods = [_sin_sufijo(a.code) for a in tb.accounts]
    return bool(cods) and sum(1 for c in cods if SAT.match(c)) >= 0.6 * len(cods)


def _ancestros(cuenta: dict, por_codigo: dict) -> list[dict]:
    out, p = [], cuenta.get("padre")
    while p and p in por_codigo:
        out.insert(0, por_codigo[p])
        p = por_codigo[p].get("padre")
    return out


COSTO_NOMBRE = [(r"sueldo|salario|mano de obra|destajo|premio|bono|aguinaldo|vacacion|prima vac|tiempo extra|gratific", "Mano de Obra directa"),
                (r"imss|infonavit|\bsar\b|rcv|isn\b|impuesto sobre nomina", "Cargas sociales e impuestos laborales"),
                (r"devoluc|descuento|rebaja|bonificac", "Devoluciones y descuentos"),
                (r"flete.*vent|envio|entrega a cliente|paqueter", "Logística a cliente")]


def _por_nombre(m: dict, cuenta: dict | None, por_codigo: dict) -> None:
    """Clasificación por reglas para catálogos que no son del SAT: la sección por el nombre de la cuenta mayor (o el
    primer dígito), la categoría por el nombre de la cuenta. Lo que cae en una categoría genérica queda marcado."""
    from .mapping import KEYWORD_RULES, norm
    if not cuenta:
        return
    try:
        sec, cat = reglas.proponer(cuenta, _ancestros(cuenta, por_codigo))
    except Exception:
        return
    n = norm(cuenta["nombre"])
    generico = False
    if sec in ("Activo", "Pasivo y Capital"):
        oficial = _oficial(cat, BS_TODAS)
        if not oficial:
            return
        m.update(category=oficial, section=CATEGORY_TO_SECTION[oficial], segment="", concept="",
                 reason="reglas del agente (nombre de la cuenta)", flagged=False, flag_reason="")
        return
    if sec == "Otras Cuentas":
        oficial = _oficial(cat, OTRAS_TODAS) or CATEGORIA_SEGURA
        generico = oficial == CATEGORIA_SEGURA
    elif sec == "Ingreso":
        oficial = "Devoluciones y descuentos" if re.search(r"devoluc|descuento|rebaja", n) else "Ingreso neto"
    elif sec == "Costo":
        oficial = next((c for p, c in COSTO_NOMBRE if re.search(p, n)), None)
        generico = oficial is None
        oficial = oficial or "Materias primas y producción"
    else:
        oficial = next((c for p, c, _ in KEYWORD_RULES if re.search(p, n)), None)
        generico = oficial is None
        oficial = oficial or "Otros gastos"
    sec_plug = CATEGORY_TO_SECTION[oficial]
    seg = next((s2 for c, s2 in PL_CATEGORIES[sec_plug] if c == oficial), "")
    m.update(category=oficial, section=sec_plug, segment=seg, concept=m.get("concept") or m["name"],
             reason=f"reglas del agente: {sec} por el nombre de la cuenta mayor", flagged=generico,
             flag_reason="Sin IA: categoría general de su sección." if generico else "")


FIJO_POR_SECCION = {"Ingreso": "Ingreso neto", "Costo": "Materias primas y producción", "Gasto": "Otros gastos"}


def _con_reglas_del_agente(m: dict, cuenta: dict | None, por_codigo: dict) -> None:
    """Sin IA, lo que las reglas del motor no resolvieron (códigos que no siguen el agrupador SAT) se acomoda con las
    reglas del agente, que leen la sección por el primer dígito y el nombre de la cuenta y de su mayor."""
    if not cuenta:
        return
    ancestros, p = [], cuenta.get("padre")
    while p and p in por_codigo:
        ancestros.insert(0, por_codigo[p])
        p = por_codigo[p].get("padre")
    try:
        sec, cat = reglas.proponer(cuenta, ancestros)
    except Exception:
        return
    if sec in ("Activo", "Pasivo y Capital"):
        oficial = _oficial(cat, BS_TODAS)
        if oficial:
            m.update(category=oficial, section=CATEGORY_TO_SECTION[oficial], segment="", concept="",
                     reason="reglas del agente (nombre de la cuenta)")
        return
    if sec == "Otras Cuentas":
        oficial = _oficial(cat, OTRAS_TODAS) or CATEGORIA_SEGURA
    else:
        actual_sec = CATEGORY_TO_SECTION.get(m.get("category"))
        oficial = m["category"] if actual_sec == sec else FIJO_POR_SECCION.get(sec, CATEGORIA_SEGURA)
    sec_plug = CATEGORY_TO_SECTION[oficial]
    seg = next((s2 for c, s2 in PL_CATEGORIES[sec_plug] if c == oficial), "")
    m.update(category=oficial, section=sec_plug, segment=seg, concept=m.get("concept") or m["name"],
             reason="reglas del agente (sección por el código y el nombre)")


def _segura(a, cuenta: dict | None) -> dict:
    """Categoría segura para una cuenta que la IA no resolvió. Queda marcada."""
    if a.kind == "resultados":
        return {"section": "Otras", "category": CATEGORIA_SEGURA, "segment": "D4", "concept": a.name,
                "confidence": 0.5, "source": "seguro", "flagged": True,
                "flag_reason": "La IA no la clasificó: se puso debajo del EBITDA para no distorsionarlo.",
                "reason": "categoría segura"}
    if a.kind == "orden":
        return {"section": "Otras", "category": CATEGORIA_SEGURA, "segment": "D4", "concept": a.name,
                "confidence": 0.3, "source": "seguro", "flagged": True,
                "flag_reason": "Cuenta de orden con saldo: hay que decidir dónde va.", "reason": "cuenta de orden"}
    cat = None
    if cuenta:
        try:
            _, nombre = reglas.proponer(cuenta, [])
            cat = _oficial(nombre, BS_TODAS)
        except Exception:
            cat = None
    if not cat:
        cat = "Otros Activos LP" if a.kind == "activo" else "Utilidades Retenidas" if a.kind == "capital" else "Otros Pasivos LP"
    return {"section": CATEGORY_TO_SECTION[cat], "category": cat, "segment": "", "concept": "", "confidence": 0.5,
            "source": "seguro", "flagged": True, "flag_reason": "La IA no la clasificó: categoría por reglas.",
            "reason": "categoría segura"}
