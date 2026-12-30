"""Todos los logos de LinkedIn al estilo 3D mate (Guía de logos 3D mate), en la Mac.

    python scripts/logos_3d_todos.py                         → Monterrey y Jalisco
    python scripts/logos_3d_todos.py --csv empresas_mty.csv  → solo uno
    python scripts/logos_3d_todos.py --limite 500            → prueba corta

Baja cada logo de LinkedIn a logos_fuente/, lo compone con scripts/logos_3d.py y lo guarda como
logos_3d/<dominio>.png (1024 px). Lo que ya está hecho se salta, así que se puede cortar y volver a correr.
Cada 100 logos arma una hoja de revisión (logos_3d/hojas/) y al final escribe logos_3d/_revisar.csv con los
dudosos. Usa todos los núcleos de la Mac. Necesita Pillow, numpy y scipy en el .venv.
"""
import argparse
import csv
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(AQUI, "scripts"))
csv.field_size_limit(10 ** 9)


def nombre_archivo(dominio):
    return re.sub(r"[^a-z0-9.-]+", "_", dominio.lower())


def bajar(f, fuente):
    base = nombre_archivo(f["dominio"])
    for ext in ("jpg", "png"):
        if os.path.exists(os.path.join(fuente, f"{base}.{ext}")):
            return os.path.join(fuente, f"{base}.{ext}"), None
    try:
        req = urllib.request.Request(f["li_logo"], headers={"User-Agent": "Mozilla/5.0"})
        datos = urllib.request.urlopen(req, timeout=20).read()
        ext = "png" if datos[:4] == b"\x89PNG" else "jpg"
        ruta = os.path.join(fuente, f"{base}.{ext}")
        with open(ruta, "wb") as s:
            s.write(datos)
        return ruta, None
    except Exception as e:
        return None, f"no se pudo bajar ({type(e).__name__})"


def componer(args):
    ruta, destino = args
    import logos_3d
    try:
        return logos_3d.procesar(ruta, destino)
    except Exception as e:
        return {"archivo": os.path.basename(ruta), "estado": "error", "notas": f"{type(e).__name__}: {e}"}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--csv", nargs="*", default=["empresas_mty.csv", "empresas_jalisco.csv"])
    p.add_argument("--limite", type=int, default=0)
    p.add_argument("--nucleos", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = p.parse_args()
    fuente, salida = os.path.join(AQUI, "logos_fuente"), os.path.join(AQUI, "logos_3d")
    hojas = os.path.join(salida, "hojas")
    for d in (fuente, salida, hojas):
        os.makedirs(d, exist_ok=True)

    filas, vistos = [], set()
    for nombre in a.csv:
        ruta = os.path.join(AQUI, nombre)
        if not os.path.exists(ruta):
            print("no existe", nombre)
            continue
        for f in csv.DictReader(open(ruta, encoding="utf-8")):
            d = (f.get("dominio") or "").strip().lower()
            if f.get("li_estado") == "ok" and f.get("li_logo") and d and d not in vistos:
                vistos.add(d)
                f["dominio"] = d
                filas.append(f)
    pendientes = [f for f in filas if not os.path.exists(os.path.join(salida, nombre_archivo(f["dominio"]) + ".png"))]
    if a.limite:
        pendientes = pendientes[:a.limite]
    print(f"{len(filas)} empresas con logo · {len(filas) - len(pendientes) if not a.limite else '-'} ya hechas · "
          f"{len(pendientes)} por hacer · {a.nucleos} núcleos", flush=True)
    nombres = {nombre_archivo(f["dominio"]): (f.get("li_nombre") or f.get("nombre") or f["dominio"]) for f in filas}

    import logos_3d
    revisar_csv = os.path.join(salida, "_revisar.csv")
    nuevo = not os.path.exists(revisar_csv)
    out = open(revisar_csv, "a", newline="", encoding="utf-8")
    w = csv.DictWriter(out, fieldnames=["archivo", "nombre", "estado", "tipo", "fondo", "regla", "notas"], extrasaction="ignore")
    if nuevo:
        w.writeheader()

    t0, hechos, n_rev, lote_hoja = time.time(), 0, 0, []
    hoja_n = len([x for x in os.listdir(hojas) if x.startswith("hoja_")])
    TANDA = 400
    with ThreadPoolExecutor(16) as red, ProcessPoolExecutor(a.nucleos) as cpu:
        for i in range(0, len(pendientes), TANDA):
            tanda = pendientes[i:i + TANDA]
            trabajos = []
            for f, (ruta, err) in zip(tanda, red.map(lambda f: bajar(f, fuente), tanda)):
                base = nombre_archivo(f["dominio"])
                if err:
                    w.writerow({"archivo": base, "nombre": nombres[base], "estado": "sin logo", "notas": err})
                    continue
                trabajos.append((ruta, os.path.join(salida, base + ".png")))
            futuros = {cpu.submit(componer, t): t for t in trabajos}
            for fu in as_completed(futuros):
                ruta, destino = futuros[fu]
                r = fu.result()
                base = os.path.splitext(os.path.basename(destino))[0]
                r["nombre"] = nombres.get(base, base)
                hechos += 1
                if r["estado"] != "ok":
                    n_rev += 1
                    w.writerow(r)
                if os.path.exists(destino) and r["estado"] != "error":
                    lote_hoja.append((destino, ("⚠ " if r["estado"] == "revisar" else "") + r["nombre"]))
                if len(lote_hoja) == 100:
                    hoja_n += 1
                    logos_3d.hoja([x for x, _ in lote_hoja], [y for _, y in lote_hoja],
                                  os.path.join(hojas, f"hoja_{hoja_n:03d}.png"))
                    lote_hoja = []
            out.flush()
            seg = (time.time() - t0) / max(hechos, 1)
            faltan = len(pendientes) - i - len(tanda)
            print(f"  {i + len(tanda)}/{len(pendientes)} · {hechos} hechos · {n_rev} para revisar · "
                  f"faltan ~{faltan * seg / 60:.0f} min", flush=True)
    if lote_hoja:
        hoja_n += 1
        logos_3d.hoja([x for x, _ in lote_hoja], [y for _, y in lote_hoja], os.path.join(hojas, f"hoja_{hoja_n:03d}.png"))
    out.close()
    print(f"Listo: {hechos} logos en logos_3d/ · {n_rev} para revisar en logos_3d/_revisar.csv · hojas en logos_3d/hojas/")


if __name__ == "__main__":
    main()
