"""Verifica el motor contra el modelo en Excel de Grupo Come Verde (Oct-26).

Los archivos del cliente NO viven en el repo. Para correr:
  MONTHLY_FIXTURES=/ruta/a/archivos pytest
con: historico_2024_2025.csv (scripts/consolidado_a_mayor.py) y el libro mayor 2026 de Odoo.
"""
import os
from pathlib import Path

import pytest

from app.ledger import merge_ledgers, parse_odoo_ledger
from app.mapping import load_library, suggest_mapping
from app.model import run_model
from app.trial_balance import build_trial_balance

FX = Path(os.environ.get("MONTHLY_FIXTURES", "/nonexistent"))
HIST = FX / "historico_2024_2025.csv"
MAYOR = FX / "Grupo_Comeverde-Archivo_de_Trabajo_Oct26Libro_Mayor_Ene-Oct_2026.csv"
pytestmark = pytest.mark.skipif(not (HIST.exists() and MAYOR.exists()), reason="sin archivos de Come Verde")


@pytest.fixture(scope="module")
def res():
    led = merge_ledgers([parse_odoo_ledger(HIST.read_bytes(), HIST.name), parse_odoo_ledger(MAYOR.read_bytes(), MAYOR.name)])
    tb = build_trial_balance(led)
    assert tb.ok
    return run_model(tb, suggest_mapping(tb, load_library()))


# Valores de la hoja "Cálculos" del Excel, columna Oct-26
EXPECTED_SUMMARY = {"Ingreso": 11_275_885, "Costo": -7_180_057, "Utilidad bruta": 4_095_828, "Gasto": -3_552_002,
                    "EBITDA": 543_827, "Otras cuentas": -392_321, "Utilidad neta": 151_505}
EXPECTED_BS = {"Bancos": 6_821_275, "Clientes": 31_869_092, "Inventario": 9_324_522, "Total activo": 59_552_313,
               "Proveedores": 26_947_062, "Pasivo circulante": 34_734_808, "Total pasivo": 31_074_277,
               "Utilidades Retenidas": 13_978_036, "Total capital": 28_478_036}
EXPECTED_CF = {"Flujo de operación": -861_482, "Flujo de inversión": -1_038_663, "Flujo de financiamiento": 4_837,
               "Flujo de efectivo": -1_895_308, "Flujo libre de efectivo": -1_491_893}
EXPECTED_KPI = {"Ingreso LTM": 140_797_043, "EBITDA LTM": 14_879_921, "Utilidad neta LTM": 8_530_097,
                "OCF LTM": 14_324_397, "Días clientes 12m": 84.20, "Días inventario 12m": 24.64,
                "Días proveedores 12m": 111.68, "Ciclo de conversión 12m": -2.84, "Ciclo de conversión 3m": 7.99,
                "Current Ratio": 1.58, "Quick Ratio": 1.31, "Capital de trabajo": 15_446_680,
                "Deuda neta": -8_291_887, "Deuda neta / EBITDA": -0.56, "Cobertura de intereses": 3.90,
                "ROE": 0.2995, "ROA": 0.1432, "Cash Runway (meses)": 1.52, "NOPAT LTM": 9_771_260}


def _close(a, b):
    return abs(a - b) <= max(1.0, abs(b) * 0.0005) if abs(b) > 10 else abs(a - b) < 0.006


def test_resumen(res):
    for k, v in EXPECTED_SUMMARY.items():
        assert _close(res["summary"]["2026-10"][k], v), k


def test_balance(res):
    for k, v in EXPECTED_BS.items():
        assert _close(res["balance"]["2026-10"][k], v), k
    assert res["checks"]["balance_cuadra"]


def test_flujo(res):
    for k, v in EXPECTED_CF.items():
        assert _close(res["cashflow"]["2026-10"][k], v), k
    assert res["checks"]["flujo_cuadra"]


def test_kpis(res):
    for k, v in EXPECTED_KPI.items():
        assert _close(res["kpis"]["2026-10"][k], v), (k, res["kpis"]["2026-10"][k], v)
