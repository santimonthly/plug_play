"""Arma la lista de empresas de Monterrey y su zona metropolitana a partir del DENUE de INEGI (gratis).

El directorio de Supabase no guarda municipio, así que la ubicación se toma del DENUE de Nuevo León:
  1) Descarga el DENUE de Nuevo León en CSV desde INEGI (DENUE → Descarga masiva → Nuevo León → CSV).
  2) python scripts/denue_monterrey.py ~/Downloads/denue_19_csv.zip
     (sirve el .zip tal cual o el .csv ya descomprimido)
Escribe scripts/monterrey.txt: los dominios (de la columna www) y las razones sociales (renglones «rs:») de los
establecimientos de los municipios de la zona metropolitana. Luego:
  python scripts/enriquecer_linkedin.py correr ... --solo scripts/monterrey.txt --presupuesto 100 --limite 0 --guardar

--municipios cambia la lista (por ejemplo --municipios "Monterrey,San Pedro Garza García") y --todo-nl toma todo el estado.
"""
import argparse
import csv
import io
import os
import re
import sys
import unicodedata
import zipfile

ZM_MONTERREY = ["Apodaca", "Cadereyta Jiménez", "El Carmen", "García", "San Pedro Garza García", "General Escobedo",
                "Guadalupe", "Juárez", "Monterrey", "Salinas Victoria", "San Nicolás de los Garza", "Santa Catarina",
                "Santiago", "Pesquería", "Ciénega de Flores", "General Zuazua"]


def plano(t: str) -> str:
    t = unicodedata.normalize("NFKD", (t or "").upper())
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip()


def dominio(www: str) -> str:
    t = (www or "").strip().lower()
    t = re.sub(r"^[a-z]+://", "", t)
    t = re.sub(r"^www\d?\.", "", t).split("/")[0].split("?")[0].strip(". ")
    return t if "." in t and " " not in t and len(t) > 3 else ""


def abrir(ruta: str):
    """El CSV del DENUE (dentro del .zip o suelto). INEGI lo publica en latin-1 o utf-8 según el año."""
    if ruta.lower().endswith(".zip"):
        z = zipfile.ZipFile(ruta)
        nombres = [n for n in z.namelist() if n.lower().endswith(".csv") and "diccionario" not in n.lower()]
        if not nombres:
            sys.exit("El .zip no trae ningún CSV.")
        datos = z.read(max(nombres, key=lambda n: z.getinfo(n).file_size))
    else:
        datos = open(ruta, "rb").read()
    for cod in ("utf-8-sig", "latin-1"):
        try:
            return io.StringIO(datos.decode(cod))
        except UnicodeDecodeError:
            continue


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("archivo", help="denue_19_csv.zip (o el .csv)")
    p.add_argument("--municipios", help="separados por coma; por omisión, la zona metropolitana de Monterrey")
    p.add_argument("--todo-nl", action="store_true", help="todo Nuevo León")
    p.add_argument("--salida", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "monterrey.txt"))
    a = p.parse_args()

    elegidos = {plano(m) for m in (a.municipios.split(",") if a.municipios else ZM_MONTERREY)}
    lector = csv.DictReader(abrir(a.archivo))
    cols = {plano(c): c for c in (lector.fieldnames or [])}
    col = lambda *ops: next((cols[o] for o in ops if o in cols), None)
    c_mun, c_rs, c_www, c_nom = col("MUNICIPIO"), col("RAZ_SOCIAL"), col("WWW"), col("NOM_ESTAB")
    if not c_mun:
        sys.exit(f"No encontré la columna de municipio. Columnas: {', '.join(lector.fieldnames or [])[:300]}")

    dominios, razones, n, por_mun = set(), set(), 0, {}
    for f in lector:
        mun = plano(f.get(c_mun, ""))
        if not a.todo_nl and mun not in elegidos:
            continue
        n += 1
        por_mun[mun] = por_mun.get(mun, 0) + 1
        d = dominio(f.get(c_www, "")) if c_www else ""
        if d:
            dominios.add(d)
        rs = (f.get(c_rs) or "").strip() if c_rs else ""
        if len(rs) > 5:
            razones.add(rs)
    with open(a.salida, "w", encoding="utf-8") as s:
        s.writelines(d + "\n" for d in sorted(dominios))
        s.writelines(f"rs:{r}\n" for r in sorted(razones))
    print(f"{n:,} establecimientos en {len(por_mun)} municipios → {len(dominios):,} dominios y {len(razones):,} razones sociales")
    for m, k in sorted(por_mun.items(), key=lambda x: -x[1])[:16]:
        print(f"   {m.title():32} {k:>8,}")
    print(f"Lista: {a.salida}")


if __name__ == "__main__":
    main()
