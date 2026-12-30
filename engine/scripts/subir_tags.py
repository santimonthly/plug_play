"""
Sube los industry tags y drivers de las empresas de LinkedIn (industry_tags.csv) a la tabla linkedin_tags de Supabase.

    python scripts/subir_tags.py

Antes: correr asignar_tags.py (arma industry_tags.csv) y supabase/migrations/0009_logos3d_tags.sql.
Se puede volver a correr: actualiza por dominio.
"""
import csv
import datetime as dt
import os
import sys

csv.field_size_limit(10 ** 9)
AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAMPOS = ["dominio", "nombre", "industry_tag_id", "industry_tag", "sector", "industria", "confianza", "regla", "drivers",
          "li_industria"]


def main():
    import httpx
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    llave = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url or not llave:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY.")
    ruta = os.path.join(AQUI, "industry_tags.csv")
    if not os.path.exists(ruta):
        sys.exit("No encuentro industry_tags.csv: corre antes scripts/asignar_tags.py.")
    ahora = dt.datetime.now(dt.timezone.utc).isoformat()
    filas = []
    for f in csv.DictReader(open(ruta, encoding="utf-8")):
        if not f.get("industry_tag_id"):
            continue
        filas.append({**{k: (f.get(k) or None) for k in CAMPOS}, "actualizado": ahora})
    filas = list({f["dominio"]: f for f in filas}.values())
    print(f"{len(filas)} empresas con industry tag por subir", flush=True)
    h = {"apikey": llave, "Authorization": f"Bearer {llave}", "Content-Type": "application/json",
         "Prefer": "resolution=merge-duplicates,return=minimal"}
    with httpx.Client(timeout=httpx.Timeout(120)) as c:
        for i in range(0, len(filas), 1000):
            r = c.post(f"{url}/rest/v1/linkedin_tags", json=filas[i:i + 1000], headers=h)
            if r.status_code >= 400:
                if "linkedin_tags" in r.text:
                    sys.exit("Falta correr supabase/migrations/0009_logos3d_tags.sql en Supabase (SQL editor).")
                sys.exit(f"Supabase rechazó el lote ({r.status_code}): {r.text[:400]}")
            print(f"  {min(i + 1000, len(filas))}/{len(filas)}", flush=True)
    print("Listo.")


if __name__ == "__main__":
    main()
