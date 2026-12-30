"""Propuesta de categoría por reglas, sin IA, para cuentas que aún no tienen mapa.

Solo propone lo que en el modelo es fijo: la sección del Estado de Resultados,
las categorías de Otras Cuentas y las del Balance. Las categorías de Ingreso,
Costo y Gasto son propias de cada empresa: esas quedan "por definir".
"""
import re
import balanza
from balanza import plano

POR_DEFINIR = "(por definir)"

SECCION_ER = [  # sobre el nombre de la cuenta de mayor; el orden importa ("costo de venta" no es venta)
    (r"DESCUENTO|DEVOLUCI|REBAJA", None),            # depende de la empresa: unas lo llevan en Ingreso y otras en Costo
    (r"FINANCIER|OTROS PRODUCTOS|OTROS GASTOS|IMPUESTO SOBRE LA RENTA|ISR|PTU|CAMBIARI", "Otras Cuentas"),
    (r"COSTO|COMPRA|INVENTARIO|PRODUCCION|FABRICACION", "Costo"),
    (r"GASTO", "Gasto"),
    (r"\bVENTAS?\b|INGRESO", "Ingreso"),
]
POR_DIGITO = {"4": "Ingreso", "5": "Costo", "6": "Gasto", "7": "Otras Cuentas", "8": "Otras Cuentas", "9": "Otras Cuentas"}

OTRAS = [
    (r"DEPRECIACI|AMORTIZACI", "Depreciación y amortización"),
    (r"CAMBIARI|TIPO DE CAMBIO", "Fluctuación cambiaria"),
    (r"\bISR\b|IMPUESTO SOBRE LA RENTA|IMPUESTO A LA UTILIDAD", "Impuestos"),
    (r"INTERES", "Gasto financiero"),
]
ACTIVO = [
    (r"AMORTIZACION ACUM", "Amortización acumulada"),
    (r"DEPRECIACI", "Depreciación acumulada"),
    (r"CAJA|FONDO FIJO", "Caja Chica"),
    (r"BANCO", "Bancos"),
    (r"INVERSION", "Inversiones temporales"),
    (r"ANTICIPO.*IMPUESTO|IMPUESTO|\bIVA\b|\bISR\b|IEPS|ACREDITA|PAGOS PROVISIONALES", "Impuestos por cobrar"),
    (r"CLIENTE", "Clientes"),
    (r"INVENTARIO|ALMACEN|MERCANCIA", "Inventario"),
    (r"ANTICIP|PAGADOS POR ADELANTADO", "Pagos anticipados"),
    (r"DEPOSITOS? EN GARANTIA", "Otros activos LP"),
    (r"PROPIEDAD|PLANTA|EQUIPO|MAQUINARIA|MOBILIARIO|EDIFICIO|TERRENO|ADAPTACION", "Activo Fijo"),
    (r"", "Cuentas por cobrar"),
]
PASIVO = [
    (r"PROVEEDOR", "Proveedores"),
    (r"ANTICIPO", "Cobros anticipados"),
    (r"IMPUESTO|RETEN|\bIVA\b|\bISR\b|IEPS|TRASLADAD|IMSS|INFONAVIT", "Impuestos por pagar"),
    (r"LARGO PLAZO", "Deuda largo plazo"),
    (r"DOCUMENTOS POR PAGAR|PRESTAMO|CREDITO|TARJETA|BANCARI|ARRENDAMIENTO FINANCIERO", "Deuda corto plazo"),
    (r"", "Cuentas por pagar"),
]
CAPITAL = [
    (r"RESULTADO|UTILIDAD|PERDIDA", "Utilidades retenidas"),
    (r"", "Capital de accionistas"),
]


def _primera(reglas, texto):
    return next(valor for patron, valor in reglas if re.search(patron, texto))


def proponer(cuenta, ancestros):
    """Devuelve (sección, categoría). `ancestros` son las cuentas de las que cuelga
    `cuenta`, de la de mayor hacia abajo (lista vacía si ella misma es de mayor)."""
    nombre = plano(cuenta["nombre"])
    nombre_mayor = plano((ancestros or [cuenta])[0]["nombre"])
    familia = " | ".join([nombre] + [plano(a["nombre"]) for a in ancestros])
    d = balanza.tramo_que_manda(cuenta["seg"])[0]
    if cuenta["tipo"] == "balance":
        if d == "1":
            return "Activo", _primera(ACTIVO, nombre + " | " + nombre_mayor)
        return "Pasivo y Capital", _primera(PASIVO if d == "2" else CAPITAL, nombre + " | " + nombre_mayor)
    seccion = next((s for patron, s in SECCION_ER if re.search(patron, nombre_mayor)), None) or POR_DIGITO.get(d, "Gasto")
    if re.search(r"DEPRECIACI|AMORTIZACI", familia):      # la depreciación siempre sale del gasto
        seccion = "Otras Cuentas"
    if seccion == "Otras Cuentas":
        if re.search(r"DEPRECIACI|AMORTIZACI", familia):
            return seccion, "Depreciación y amortización"
        return seccion, next((cat for patron, cat in OTRAS if re.search(patron, nombre)), "Otros ingresos/gastos")
    return seccion, POR_DEFINIR
