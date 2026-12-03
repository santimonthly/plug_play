"""Catálogo del modelo financiero Monthly (estructura del Input).

Secciones del estado de resultados y categorías del balance, con el código de
segmento que usa el modelo (Ingreso_1, Costo_1..5, Gasto_1..5, D1..D5).
"""

PL_SECTIONS = ["Ingreso", "Costo", "Gasto", "Otras"]

PL_CATEGORIES: dict[str, list[tuple[str, str]]] = {
    "Ingreso": [("Ingreso neto", "Ingreso_1")],
    "Costo": [
        ("Materias primas y producción", "Costo_1"),
        ("Mano de Obra directa", "Costo_2"),
        ("Cargas sociales e impuestos laborales", "Costo_3"),
        ("Devoluciones y descuentos", "Costo_4"),
        ("Logística a cliente", "Costo_5"),
    ],
    "Gasto": [
        ("Nómina y prestaciones", "Gasto_1"),
        ("Cargas sociales e impuestos", "Gasto_2"),
        ("Servicios, instalaciones y honorarios", "Gasto_3"),
        ("Ventas, marketing y logística", "Gasto_4"),
        ("Otros gastos", "Gasto_5"),
    ],
    "Otras": [
        ("Depreciación y amortización", "D1"),
        ("Gasto financiero", "D2"),
        ("Fluctuación Cambiaria", "D3"),
        ("Otros Ingresos/Gastos", "D4"),
        ("Impuestos", "D5"),
    ],
}

BS_CATEGORIES: dict[str, list[str]] = {
    "Activo circulante": [
        "Bancos", "Caja Chica", "Inversiones Temporales", "Inventario", "Clientes",
        "Impuestos por Cobrar", "Cuentas por Cobrar", "Pagos Anticipados",
    ],
    "Activo no circulante": [
        "Activo Fijo", "Activo Intangible", "Otros Activos LP", "Depreciación Acumulada", "Amortización Acumulada",
    ],
    "Pasivo circulante": [
        "Proveedores", "Impuestos por Pagar", "Cobros Anticipados", "Cuentas por Pagar", "Deuda Corto Plazo",
    ],
    "Pasivo no circulante": ["Deuda Largo Plazo", "Otros Pasivos LP"],
    "Capital": ["Capital de Accionistas", "Utilidades Retenidas"],
}

CATEGORY_TO_SECTION: dict[str, str] = {}
CATEGORY_TO_SEGMENT: dict[str, str] = {}
for sec, cats in PL_CATEGORIES.items():
    for c, seg in cats:
        CATEGORY_TO_SECTION[c] = sec
        CATEGORY_TO_SEGMENT[c] = seg
for grp, cats in BS_CATEGORIES.items():
    for c in cats:
        CATEGORY_TO_SECTION[c] = grp

ASSET_GROUPS = ("Activo circulante", "Activo no circulante")
LIAB_GROUPS = ("Pasivo circulante", "Pasivo no circulante")


def is_pl(category: str) -> bool:
    return CATEGORY_TO_SECTION.get(category) in PL_SECTIONS


def catalog_dict() -> dict:
    return {
        "pl": {s: [{"category": c, "segment": seg} for c, seg in cats] for s, cats in PL_CATEGORIES.items()},
        "bs": BS_CATEGORIES,
    }
