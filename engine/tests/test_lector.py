"""Casos del Lector que salieron de archivos reales de clientes."""
import csv

from app import lector
from tests.test_alta import _balanza_chica


def test_mes_no_sale_de_un_importe():
    # Andromeda: "-272069.08" se leía como 2069-08
    assert lector._mes_en_texto("Balanza de comprobación al 31/Mar/2025 Fecha: 05/Mar/2026 Gastos -272069.08") == "2025-03"


def test_mes_de_reporte_sap():
    # TMK: "Períodos informe 04-04 2025"
    assert lector._mes_en_texto("Períodos de arrastre 01-03 2025 Períodos informe 04-04 2025") == "2025-04"


def test_nombre_de_hoja_manda_sobre_encabezado_copiado():
    filas = [["Balanza de comprobación al 28/Feb/2025"]]
    assert lector._mes_de_balanza(filas, "MAR25") == "2025-03"
    assert lector._mes_de_balanza(filas, "Hoja1") == "2025-02"


def test_libro_solo_con_cuentas_que_se_movieron(tmp_path):
    # Del Puerto: el capital no viene en el reporte; la diferencia es la misma al inicio y al final del mes
    filas = [f for f in _balanza_chica() if not (len(f) > 1 and f[0] == "301.00")]
    ruta = tmp_path / "balanza_2026-03.csv"
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(filas)
    tb, _, _ = lector.leer_archivos([str(ruta)])
    estados = {c.id: c.status for c in tb.checks}
    assert estados["sin_movimiento"] == "warn"
    assert estados["cuadre"] == "ok" and estados["saldos"] == "ok"
    renglon = next(a for a in tb.accounts if a.code == "3998")
    assert abs(renglon.closing["2026-03"] + 700) < 0.01           # el capital que faltaba, con signo acreedor


def test_balanza_de_odoo_con_debito_y_credito(tmp_path):
    # Treolo: "101.01.02 Caja" en una celda y tres pares Débito/Crédito; el grupo "1 Activos" no se suma
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sep25"
    ws.append(["", "Balance inicial", "", "sep. 2025", "", "Balance final", ""])
    ws.append([])
    ws.append(["", "Débito", "Crédito", "Débito", "Crédito", "Débito", "Crédito"])
    ws.append(["1 Activos", 1000, None, 500, 200, 1300, None])
    ws.append(["102.01 Bancos", 1000, None, 500, 200, 1300, None])
    ws.append(["102.01.01 Banorte", 1000, None, 500, 200, 1300, None])
    ws.append(["201.01.01 Proveedores", None, 300, 100, 150, None, 350])
    ws.append(["301.01.01 Capital social", None, 700, None, None, None, 700])
    ws.append(["401.01.01 Ventas", None, None, None, 400, None, 400])
    ws.append(["501.01.01 Costo de ventas", None, None, 150, None, 150, None])
    for n in range(10, 22):
        ws.append([f"1{n:02d}.01.01 Cuenta {n}", None, None, None, None, None, None])
    ws.append(["Total", 1000, 1000, 750, 750, 1450, 1450])
    ruta = tmp_path / "BC 09.xlsx"
    wb.save(ruta)
    tb, _, _ = lector.leer_archivos([str(ruta)])
    assert tb.months == ["2025-09"] and tb.ok
    assert abs(sum(a.closing["2025-09"] for a in tb.accounts if a.code.startswith("1")) - 1300) < 0.01


def test_estado_financiero_armado_se_omite_con_la_balanza(tmp_path):
    ruta_bc = tmp_path / "balanza_2026-03.csv"
    with open(ruta_bc, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(_balanza_chica())
    ruta_er = tmp_path / "ER.csv"
    with open(ruta_er, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["Estado de resultados"], ["Ventas", "400"], ["Costo", "120"]])
    tb, notas, _ = lector.leer_archivos([str(ruta_er), str(ruta_bc)])
    assert tb.months == ["2026-03"]
    assert any(n.startswith("Se omitió ER.csv") and "estado financiero ya armado" in n for n in notas)
