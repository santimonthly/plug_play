"""
Guarda el nombre de LinkedIn en directorio_marcas.linkedin_nombre, para que el buscador muestre el nombre comercial de
las empresas del DENUE que no tienen uno. Solo las que se confirmaron por su sitio web (Monterrey y Jalisco).

    python scripts/nombres_linkedin.py                  → empresas_mty.csv y empresas_jalisco.csv
    python scripts/nombres_linkedin.py --csv otra.csv

Antes: correr supabase/migrations/0007_buscador.sql (crea la columna). Se puede volver a correr.
"""
import argparse
import csv
import os
import sys
from concurrent.futures import ThreadPoolExecutor

csv.field_size_limit(10 ** 9)
AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--csv", nargs="+", default=["empresas_mty.csv", "empresas_jalisco.csv"])
    a = p.parse_args()
    import httpx
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    llave = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url or not llave:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY.")
    nombres = {}
    for nombre in a.csv:
        ruta = os.path.join(AQUI, nombre)
        if not os.path.exists(ruta):
            print("no existe", nombre)
            continue
        for f in csv.DictReader(open(ruta, encoding="utf-8")):
            if f.get("li_estado") == "ok" and f.get("guardado") == "directorio" and f.get("li_nombre") and f.get("dominio"):
                nombres[f["dominio"].strip().lower()] = f["li_nombre"].strip()
    print(f"{len(nombres)} empresas del directorio con nombre de LinkedIn", flush=True)
    h = {"apikey": llave, "Authorization": f"Bearer {llave}", "Content-Type": "application/json", "Prefer": "return=minimal"}
    cli = httpx.Client(timeout=httpx.Timeout(60), limits=httpx.Limits(max_connections=16))
    errores = []

    def una(par):
        dom, nom = par
        for _ in range(3):
            try:
                r = cli.patch(f"{url}/rest/v1/directorio_marcas", params={"dominio": f"eq.{dom}"},
                              json={"linkedin_nombre": nom}, headers=h)
                if r.status_code < 400:
                    return
                if "linkedin_nombre" in r.text:
                    errores.append("falta correr supabase/migrations/0007_buscador.sql en Supabase (SQL editor)")
                    return
                errores.append(f"{dom}: {r.status_code} {r.text[:120]}")
                return
            except httpx.TransportError:
                continue
        errores.append(f"{dom}: sin respuesta")

    hechos = 0
    with ThreadPoolExecutor(8) as ex:
        for _ in ex.map(una, nombres.items()):
            hechos += 1
            if hechos % 500 == 0:
                print(f"  {hechos}/{len(nombres)}", flush=True)
    print(f"Listo: {len(nombres) - len(errores)} nombres guardados · errores {len(errores)}")
    for e in errores[:5]:
        print("  ", e)


if __name__ == "__main__":
    main()
