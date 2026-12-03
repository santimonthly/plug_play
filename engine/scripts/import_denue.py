"""Importa el DENUE del INEGI (CSV descargado de inegi.org.mx/app/descarga) al directorio.

Uso:
  python scripts/import_denue.py denue_inegi_31-33_.csv [--min-personal "11 a 30 personas"] [--limite 50000]

Escribe engine/storage/companies.json, que reemplaza a seed/companies.json.
Solo usa datos públicos del establecimiento (nombre, giro, municipio, estado, tamaño, sitio web).
"""
import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.ledger import _decode  # noqa: E402
from app.store import ROOT  # noqa: E402

TAMANOS = ["0 a 5 personas", "6 a 10 personas", "11 a 30 personas", "31 a 50 personas",
           "51 a 100 personas", "101 a 250 personas", "251 y más personas"]


def slugify(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:80]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--min-personal", default="11 a 30 personas")
    ap.add_argument("--limite", type=int, default=50000)
    a = ap.parse_args()
    min_i = TAMANOS.index(a.min_personal)
    rows = csv.DictReader(io.StringIO(_decode(Path(a.csv).read_bytes())))
    out, seen = [], set()
    for r in rows:
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
        size = r.get("per_ocu", "")
        if size in TAMANOS and TAMANOS.index(size) < min_i:
            continue
        name = (r.get("raz_social") or r.get("nom_estab") or "").title()
        if not name:
            continue
        slug = slugify(f"{name}-{r.get('municipio', '')}")
        if slug in seen:
            continue
        seen.add(slug)
        out.append({
            "slug": slug, "name": name, "legal_name": r.get("raz_social", ""),
            "industry": r.get("nombre_act", ""), "city": r.get("municipio", "").title(),
            "state": r.get("entidad", "").title(), "size": size, "website": r.get("www", "").lower(),
            "source": "DENUE (INEGI)", "denue_id": r.get("id", ""), "founded": "",
        })
        if len(out) >= a.limite:
            break
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "companies.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"{len(out)} empresas → {ROOT / 'companies.json'}")


if __name__ == "__main__":
    main()
