"""
Sube los logos 3D mate (logos_3d/<dominio>.png) a Supabase Storage y los conecta al directorio.

    python scripts/subir_logos3d.py               → todos los de logos_3d/
    python scripts/subir_logos3d.py --limite 50   → prueba corta

- Bucket "logos", carpeta logos3d/. Se guarda la dirección en directorio_marcas.logo3d_url (empresas del DENUE con ese
  dominio) y en empresas_linkedin.logo3d_url (las nuevas de LinkedIn).
- Los marcados para revisar en logos_3d/_revisar.csv NO reemplazan un logo que ya exista: solo se usan donde la
  empresa no tiene ninguno. Los demás sí se muestran en lugar del logo de siempre (que se queda guardado).
- Reanudable: anota lo subido en logos_3d/_subidos.txt y se lo salta al volver a correr.

Antes: correr supabase/migrations/0009_logos3d_tags.sql.
"""
import argparse
import csv
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETA = os.path.join(AQUI, "logos_3d")
BUCKET = "logos"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limite", type=int, default=0)
    p.add_argument("--hilos", type=int, default=8)
    a = p.parse_args()
    import httpx
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    llave = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url or not llave:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY.")
    h = {"apikey": llave} if llave.startswith("sb_") else {"apikey": llave, "Authorization": f"Bearer {llave}"}

    dudosos = set()
    rev = os.path.join(CARPETA, "_revisar.csv")
    if os.path.exists(rev):
        for f in csv.DictReader(open(rev, encoding="utf-8")):
            if f.get("estado") in ("revisar", "error"):
                dudosos.add(os.path.splitext(f["archivo"])[0])
    hecho_txt = os.path.join(CARPETA, "_subidos.txt")
    hechos = set(open(hecho_txt).read().split()) if os.path.exists(hecho_txt) else set()
    pngs = sorted(x[:-4] for x in os.listdir(CARPETA) if x.endswith(".png"))
    pend = [d for d in pngs if d not in hechos]
    if a.limite:
        pend = pend[:a.limite]
    print(f"{len(pngs)} logos 3D · {len(hechos)} ya subidos · {len(pend)} por subir · "
          f"{len(dudosos & set(pend))} marcados para revisar (no reemplazan un logo existente)", flush=True)

    cli = httpx.Client(timeout=httpx.Timeout(60), limits=httpx.Limits(max_connections=a.hilos * 2))
    candado = threading.Lock()
    cuenta = {"ok": 0, "error": 0}
    salida = open(hecho_txt, "a")

    def una(dom):
        ruta = f"logos3d/{dom}.png"
        publico = f"{url}/storage/v1/object/public/{BUCKET}/{ruta}"
        try:
            with open(os.path.join(CARPETA, dom + ".png"), "rb") as fh:
                datos = fh.read()
            for intento in range(3):
                try:
                    s = cli.post(f"{url}/storage/v1/object/{BUCKET}/{ruta}", content=datos,
                                 headers={**h, "Content-Type": "image/png", "x-upsert": "true",
                                          "Cache-Control": "max-age=31536000"})
                    break
                except httpx.TransportError:
                    if intento == 2:
                        raise
            if s.status_code >= 300:
                raise RuntimeError(f"storage {s.status_code} {s.text[:120]}")
            filtro = {"dominio": f"eq.{dom}"}
            if dom in dudosos:                       # un dudoso solo entra donde no hay logo
                filtro["logo_url"] = "is.null"
            for tabla in ("directorio_marcas", "empresas_linkedin"):
                r = cli.patch(f"{url}/rest/v1/{tabla}", params=filtro, json={"logo3d_url": publico},
                              headers={**h, "Content-Type": "application/json", "Prefer": "return=minimal"})
                if r.status_code >= 400:
                    if "logo3d_url" in r.text:
                        raise RuntimeError("falta correr supabase/migrations/0009_logos3d_tags.sql")
                    raise RuntimeError(f"{tabla} {r.status_code} {r.text[:120]}")
            with candado:
                cuenta["ok"] += 1
                salida.write(dom + "\n")
        except Exception as e:  # noqa: BLE001
            with candado:
                cuenta["error"] += 1
                if cuenta["error"] <= 5:
                    print(f"    error en {dom}: {e}", flush=True)
                if "0009" in str(e):
                    os._exit(1)
        n = cuenta["ok"] + cuenta["error"]
        if n % 1000 == 0:
            with candado:
                salida.flush()
            print(f"  {n}/{len(pend)} · subidos {cuenta['ok']} · error {cuenta['error']}", flush=True)

    with ThreadPoolExecutor(a.hilos) as ex:
        list(ex.map(una, pend))
    salida.close()
    print(f"Listo: {cuenta['ok']} logos subidos · errores {cuenta['error']} (vuelve a correr para reintentarlos)")


if __name__ == "__main__":
    main()
