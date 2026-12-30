"""El alta con IA (simulada) produce un mapeo con las categorías de la empresa, sin aprobación, y el modelo cuadra.

No llama a la IA: se sustituye `categorizar.proponer_mapa` por una respuesta fija con la misma forma."""
import asyncio
import os

import pytest

from app import alta, lector
from app.model import run_model


def _balanza_chica():
    filas = [["Cuenta", "Nombre", "Saldo inicial", "Cargos", "Abonos", "Saldo final"],
             ["Balanza de comprobación al 31/Mar/2026"],
             ["102.00", "Bancos", 1000, 500, 200, 1300],
             ["102.01", "Banorte", 1000, 500, 200, 1300],
             ["201.00", "Proveedores", -300, 100, 150, -350],
             ["301.00", "Capital social", -700, 0, 0, -700],
             ["401.00", "Ventas", 0, 0, 400, -400],
             ["501.00", "Costo de ventas", 0, 120, 0, 120],
             ["601.00", "Gastos generales", 0, 25, 0, 25],
             ["601.01", "Renta", 0, 20, 0, 20],
             ["601.02", "Papelería", 0, 5, 0, 5],
             ["613.00", "Depreciación", 0, 5, 0, 5]]
    # cuentas sin saldo para que parezca una balanza completa (el lector pide al menos 15 cuentas)
    filas += [[f"1{n:02d}.01", f"Cuenta de activo {n}", 0, 0, 0, 0] for n in range(10, 22)]
    filas.insert(0, ["EMPRESA DE PRUEBA SA DE CV"])
    return filas


@pytest.fixture
def tb_y_cuentas(tmp_path):
    import csv
    ruta = tmp_path / "balanza_2026-03.csv"
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(_balanza_chica())
    tb, notas, extra = lector.leer_archivos([str(ruta)])
    return tb, extra["cuentas_ultimo_mes"]


def test_lector_arma_la_balanza(tb_y_cuentas):
    tb, _ = tb_y_cuentas
    assert tb.months == ["2026-03"]
    assert tb.ok
    codigos = {a.code for a in tb.accounts}
    assert "102.01" in codigos and "102.00" not in codigos          # solo último nivel
    assert abs(sum(a.closing["2026-03"] for a in tb.accounts)) < 0.01


def test_alta_con_ia_simulada(monkeypatch, tb_y_cuentas):
    tb, cuentas = tb_y_cuentas

    async def falso(cuentas, cliente, giro, nivel, claude, ejemplos, uso):
        return ({"categorias": [{"seccion": "Ingreso", "segmento": 1, "nombre": "Venta de producto"},
                                {"seccion": "Costo", "segmento": 1, "nombre": "Costo del producto"},
                                {"seccion": "Gasto", "segmento": 1, "nombre": "Gastos de oficina"}],
                 "cuentas": {"401.00": {"seccion": "Ingreso", "categoria": "Venta de producto", "concepto": "Ventas"},
                             "501.00": {"seccion": "Costo", "categoria": "Costo del producto", "concepto": "Costo"},
                             "601.01": {"seccion": "Gasto", "categoria": "Gastos de oficina", "concepto": "Renta"},
                             "613.00": {"seccion": "Otras Cuentas", "categoria": "Depreciación y amortización"},
                             "102.00": {"seccion": "Activo", "categoria": "Bancos"},
                             "201.00": {"seccion": "Pasivo y Capital", "categoria": "Proveedores"},
                             "301.00": {"seccion": "Pasivo y Capital", "categoria": "Capital de Accionistas"}},
                 "notas": ["una nota"], "modelo": "simulado"}, [])

    monkeypatch.setattr(alta, "ia_disponible", lambda: True)
    monkeypatch.setattr(alta.categorizar, "crear_cliente", lambda: None)
    monkeypatch.setattr(alta.categorizar, "proponer_mapa", falso)
    mapeo, info = alta.proponer_mapeo(tb, cuentas, {"name": "Prueba"})
    por = {m["code"]: m for m in mapeo}
    assert info["metodo"] == "ia"
    assert por["401.00"]["category"] == "Venta de producto" and por["401.00"]["section"] == "Ingreso"
    assert por["102.01"]["category"] == "Bancos"                  # heredado de la cuenta mayor
    assert por["613.00"]["category"] == "Depreciación y amortización"
    # la IA no contestó 601-002: va a categoría segura, marcada, sin bloquear
    assert por["601.02"]["flagged"] and por["601.02"]["category"] == alta.CATEGORIA_SEGURA
    assert not any(m["needs_review"] for m in mapeo)
    res = run_model(tb, mapeo, info["categorias"])
    s = res["summary"]["2026-03"]
    assert round(s["Ingreso"]) == 400 and round(s["Costo"]) == -120 and round(s["Gasto"]) == -20
    assert round(s["Utilidad neta"]) == 400 - 120 - 25 - 5
    assert abs(res["balance"]["2026-03"]["Check"]) < 0.01
    cats = [c["category"] for sec in res["pl"] for c in sec["categories"]]
    assert "Venta de producto" in cats and "Gastos de oficina" in cats


def test_sin_ia_usa_reglas(monkeypatch, tb_y_cuentas):
    tb, cuentas = tb_y_cuentas
    from app.mapping import suggest_mapping
    monkeypatch.setattr(alta, "ia_disponible", lambda: False)
    mapeo, info = alta.proponer_mapeo(tb, cuentas, {"name": "Prueba"}, reglas_motor=lambda t: suggest_mapping(t, {"accounts": [], "groups": []}))
    assert info["metodo"] == "reglas"
    assert not any(m["needs_review"] for m in mapeo)
    res = run_model(tb, mapeo, info["categorias"])
    assert abs(res["balance"]["2026-03"]["Check"]) < 0.01
