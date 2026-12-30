"""
Agrega la Base de empresas de México de Monthly a Supabase (tablas empresas_monthly y empresas_monthly_financieros).

    python scripts/agregar_base_monthly.py "Base_de_empresas_Mexico_-_Monthly.xlsx" --revisar   → solo arma un CSV, no sube nada
    python scripts/agregar_base_monthly.py "Base_de_empresas_Mexico_-_Monthly.xlsx"             → sube

Antes: correr supabase/migrations/0005_empresas_monthly.sql. Después: 0006_cruzar_base_monthly.sql, que marca cuáles ya
estaban en el directorio (por razón social contra el DENUE y por dominio).

A cada empresa le pone el industry tag de Monthly y sus drivers por su código NAICS (igual que asignar_tags.py).
Las ventas y el EBIT se quedan en tablas privadas: no se muestran en el perfil público.
Se puede volver a correr: actualiza lo que ya subió (por ID).
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asignar_tags as T  # noqa: E402

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

COL = {"ID": "id_monthly", "Empresa": "nombre", "Industria": "industria", "Subindustria": "subindustria",
       "Actividad principal": "actividad", "Descripción": "descripcion", "Sitio web": "sitio_web", "Ciudad": "ciudad",
       "Ventas (MXN M)": "ventas_mxn_m", "Año de ventas": "anio_ventas", "Otros datos de ventas (MXN M)": "otras_ventas_mxn_m",
       "Fuente de ventas": "fuente_ventas", "EBIT (MXN M)": "ebit_mxn_m", "Margen EBIT": "margen_ebit",
       "Utilidad antes de impuestos (MXN M)": "uai_mxn_m", "Empleados": "empleados", "Empleados (rango)": "empleados_rango",
       "Año de empleados": "anio_empleados", "Auditado": "auditado", "Consolidado": "consolidado",
       "Otras industrias": "otras_industrias", "Otras actividades (NAICS)": "otras_actividades", "Código NAICS": "naics",
       "Revisar": "revisar"}
FIN = {"Año": "periodo", "Ventas (MXN M)": "ventas", "Margen bruto": "margen_bruto", "EBIT (MXN M)": "ebit",
       "Margen EBIT": "margen_ebit", "Utilidad antes de impuestos (MXN M)": "uai", "Impuestos (MXN M)": "impuestos",
       "Utilidad neta (MXN M)": "utilidad_neta", "Activos totales (MXN M)": "activos",
       "Propiedad, planta y equipo (MXN M)": "ppe", "Intangibles (MXN M)": "intangibles", "Efectivo (MXN M)": "efectivo",
       "Pasivos totales (MXN M)": "pasivos", "Capital contable (MXN M)": "capital", "Deuda (MXN M)": "deuda", "Fuente": "fuente"}
TEXTO = {"anio_ventas", "anio_empleados", "naics", "otras_ventas_mxn_m", "periodo"}


def dominio(url):
    d = re.sub(r"^(https?://)?(www\.)?", "", (url or "").strip().lower()).split("/")[0].split("?")[0].split("#")[0]
    return d if "." in d else None


def hoja(wb, nombre):
    filas = list(wb[nombre].iter_rows(values_only=True))
    enc = [str(h).strip() if h is not None else "" for h in filas[0]]
    return [dict(zip(enc, f)) for f in filas[1:] if f and f[0] is not None]


def limpio(k, v):
    if v is None or v == "":
        return None
    if k in TEXTO:
        return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip()
    if k == "empleados":
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return None
    if isinstance(v, (int, float)):
        return float(v) if k not in ("id_monthly",) else int(v)
    return str(v).strip()


def leer(ruta):
    import openpyxl
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    cat = json.load(open(os.path.join(AQUI, "cat_tags_kpis.json"), encoding="utf-8"))
    tags = {t[0]: t for t in cat["industry_tags"]["filas"]}
    drivers = T.drivers_por_tag(tags, cat["kpis"])
    empresas, vistos = [], set()
    for r in hoja(wb, "Empresas"):
        e = {COL[k]: limpio(COL[k], v) for k, v in r.items() if k in COL}
        if e.get("id_monthly") is None or e["id_monthly"] in vistos or not e.get("nombre"):
            continue
        vistos.add(e["id_monthly"])
        e["dominio"] = dominio(e.get("sitio_web"))
        naics = " ".join(filter(None, [e.get("naics"), " ".join(re.findall(r"\((\d{3,6})\)", e.get("otras_actividades") or ""))]))
        tid, conf, _ = T.asignar({"nombre": e["nombre"], "li_descripcion": e.get("descripcion") or "", "li_industria": "",
                                  "naics": naics}, tags)
        t = tags.get(tid)
        e.update(industry_tag_id=tid, industry_tag=t[4] if t else None, sector=t[2] if t else None,
                 tag_confianza=conf, drivers=" | ".join(drivers.get(tid, [])) if tid else None)
        empresas.append(e)
    fin = []
    for nombre_hoja, per in (("Detalle financiero", "Año"), ("Ventas adicionales", "Periodo")):
        if nombre_hoja not in wb.sheetnames:
            continue
        for r in hoja(wb, nombre_hoja):
            f = {"id_monthly": int(r["ID"]), "periodo": limpio("periodo", r.get(per))}
            for k, campo in FIN.items():
                if k in r and campo != "periodo":
                    f[campo] = limpio(campo, r[k])
            if f["id_monthly"] in vistos and f["periodo"]:
                fin.append(f)
    fin = list({(f["id_monthly"], f["periodo"]): f for f in fin}.values())
    return empresas, fin


def subir(empresas, fin):
    import httpx
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    llave = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url or not llave:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY.")
    h = {"apikey": llave, "Authorization": f"Bearer {llave}", "Content-Type": "application/json",
         "Prefer": "resolution=merge-duplicates,return=minimal"}
    ahora = dt.datetime.now(dt.timezone.utc).isoformat()
    with httpx.Client(timeout=httpx.Timeout(120)) as c:
        for tabla, filas, tam in (("empresas_monthly", empresas, 500), ("empresas_monthly_financieros", fin, 500)):
            # todas las filas de un lote con las mismas llaves (lo pide la API de Supabase)
            llaves = sorted({k for f in filas for k in f})
            for i in range(0, len(filas), tam):
                lote = [{k: f.get(k) for k in llaves} | ({"actualizado": ahora} if tabla == "empresas_monthly" else {})
                        for f in filas[i:i + tam]]
                for intento in range(3):
                    try:
                        r = c.post(f"{url}/rest/v1/{tabla}", json=lote, headers=h)
                        break
                    except httpx.TransportError:
                        if intento == 2:
                            raise
                if r.status_code == 404 or (r.status_code >= 400 and tabla in r.text and "does not exist" in r.text):
                    sys.exit("Falta correr supabase/migrations/0005_empresas_monthly.sql en Supabase (SQL editor).")
                if r.status_code >= 400:
                    sys.exit(f"Supabase rechazó el lote de {tabla} ({r.status_code}): {r.text[:400]}\n"
                             f"Lo subido hasta aquí quedó; vuelve a correr para seguir. Pégale esto a Claude.")
                n = min(i + tam, len(filas))
                if n % 5000 < tam or n == len(filas):
                    print(f"  {tabla}: {n}/{len(filas)}", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("excel")
    p.add_argument("--revisar", action="store_true", help="solo escribe base_monthly_revisar.csv, no sube nada")
    a = p.parse_args()
    empresas, fin = leer(a.excel)
    con = lambda k: sum(1 for e in empresas if e.get(k))
    print(f"{len(empresas)} empresas · {con('dominio')} con sitio web · {con('ventas_mxn_m')} con ventas · "
          f"{con('industry_tag_id')} con industry tag · {len(fin)} renglones de detalle financiero")
    conf = {}
    for e in empresas:
        conf[e["tag_confianza"]] = conf.get(e["tag_confianza"], 0) + 1
    print("  tag por confianza:", ", ".join(f"{k} {v}" for k, v in sorted(conf.items(), key=lambda x: -x[1])))
    if a.revisar:
        salida = os.path.join(AQUI, "base_monthly_revisar.csv")
        with open(salida, "w", newline="", encoding="utf-8") as s:
            w = csv.DictWriter(s, fieldnames=list(empresas[0].keys()))
            w.writeheader()
            w.writerows(empresas)
        print(f"Revisa {salida}. Para subir, corre lo mismo sin --revisar.")
        return
    subir(empresas, fin)
    print("Listo. Ahora corre supabase/migrations/0006_cruzar_base_monthly.sql en Supabase para ver cuáles ya estaban.")


if __name__ == "__main__":
    main()
