"""Baja logos originales de LinkedIn a logos_fuente/ para probar el estilo 3D mate.
    python scripts/bajar_logos_muestra.py            → 100 de Monterrey, de varios tamaños de empresa
    python scripts/bajar_logos_muestra.py --n 300
Solo usa la biblioteca estándar de Python."""
import csv, os, re, sys, urllib.request
aqui = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
n = int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 100
filas = [f for f in csv.DictReader(open(os.path.join(aqui, "empresas_mty.csv"), encoding="utf-8"))
         if f.get("li_estado") == "ok" and f.get("li_logo") and f.get("dominio")]
# de todo un poco: las más grandes y luego saltando, para ver logos de empresas chicas también
paso = max(1, len(filas) // n)
muestra = (filas[:n // 2] + filas[n // 2::paso])[:n]
dest = os.path.join(aqui, "logos_fuente")
os.makedirs(dest, exist_ok=True)
ok = 0
for f in muestra:
    nombre = re.sub(r"[^a-z0-9.-]+", "_", f["dominio"].lower())
    try:
        req = urllib.request.Request(f["li_logo"], headers={"User-Agent": "Mozilla/5.0"})
        datos = urllib.request.urlopen(req, timeout=20).read()
        ext = "png" if datos[:4] == b"\x89PNG" else "jpg"
        with open(os.path.join(dest, f"{nombre}.{ext}"), "wb") as s:
            s.write(datos)
        ok += 1
    except Exception as e:
        print("no se pudo:", f["dominio"], type(e).__name__)
with open(os.path.join(dest, "_nombres.csv"), "w", newline="", encoding="utf-8") as s:
    w = csv.writer(s); w.writerow(["dominio", "nombre", "industria", "empleados"])
    for f in muestra:
        w.writerow([f["dominio"], f["li_nombre"] or f["nombre"], f["li_industria"], f["li_empleados"]])
print(f"{ok} logos en {dest}")
