from app.mapping import rule_for


def test_reglas_sat_basicas():
    assert rule_for("401.01.01", "Ventas")[0] == "Ingreso neto"
    assert rule_for("501.06.01", "Sueldos y salarios")[0] == "Mano de Obra directa"
    assert rule_for("601.26.01", "Cuotas al IMSS")[0] == "Cargas sociales e impuestos"
    assert rule_for("602.61.01", "Publicidad digital")[0] == "Ventas, marketing y logística"
    assert rule_for("613.02.01", "Depreciación de maquinaria")[0] == "Depreciación y amortización"
    assert rule_for("102.01.05", "BANREGIO")[0] == "Bancos"
    assert rule_for("153.01.01", "Maquinaria y equipo")[0] == "Activo Fijo"
    assert rule_for("201.01.01", "Proveedores nacionales")[0] == "Proveedores"
    assert rule_for("899.01.01", "Otras cuentas de orden")[1] < 0.8
