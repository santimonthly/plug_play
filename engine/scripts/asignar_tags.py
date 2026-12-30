"""
Industry tag y drivers (KPIs) de Monthly para las empresas del directorio, sin IA.

    python scripts/asignar_tags.py --catalogo cat_tags_kpis.json --csv empresas_mty.csv empresas_jalisco.csv

- Industry tag: por la industria de LinkedIn (mapa_linkedin.MAPA), afinado con palabras del nombre y la descripción
  (mapa_linkedin.REGLAS). Sin industria de LinkedIn, por el código NAICS de Apollo y las mismas palabras.
- Confianza: alta (una regla de palabras lo confirmó y el tag es específico), media (solo la industria de LinkedIn),
  baja (un tag genérico "Otro..." o solo el NAICS). Las de confianza baja son las primeras a revisar.
- Drivers: los KPIs de la sección KPIs del catálogo de Monthly del sector del tag que más se parecen a la definición
  del tag (hasta 6). Se calculan una vez por tag.

Escribe industry_tags.csv (dominio, nombre, industry_tag_id, industry_tag, sector, industria, ruta, confianza,
regla, drivers) y un resumen por sector.
"""
import argparse
import collections
import csv
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mapa_linkedin import MAPA, REGLAS, SECTOR_KPI  # noqa: E402

csv.field_size_limit(10 ** 9)

# NAICS (3 dígitos) → tag por defecto, para las empresas sin industria de LinkedIn
NAICS3 = {
    "111": "AGR-HOR-005", "112": "AGR-GAN-007", "113": "CST-MAT-006", "114": "AGR-PES-004", "115": "AGR-SAG-005",
    "211": "ENE-HID-006", "212": "ENE-MIN-006", "213": "ENE-SPE-004", "221": "ENE-ELE-005",
    "236": "CST-EDI-005", "237": "CST-INF-004", "238": "CST-ESO-006",
    "311": "ALB-PRO-001", "312": "ALB-BEB-007", "313": "MAN-TEX-001", "314": "MAN-TEX-005", "315": "MAN-TEX-002", "316": "MAN-TEX-005",
    "321": "CST-MAT-006", "322": "MAN-EMP-005", "323": "MAN-IMP-003", "324": "ENE-HID-005", "325": "MAN-QUI-001", "326": "MAN-PLA-001",
    "327": "CST-MAT-001", "331": "MAN-MET-005", "332": "MAN-MET-002", "333": "MAN-MAQ-001", "334": "MAN-ELE-003", "335": "EQP-ELE-001",
    "336": "MAN-AUT-001", "337": "CON-HOG-001", "339": "MAN-MAQ-006",
    "423": "CON-ESP-007", "424": "ALB-PRO-003", "425": "CON-ESP-007",
    "441": "MOV-AUT-001", "444": "CST-MAT-002", "445": "CON-SUP-002", "446": "SAL-FAR-003", "447": "ENE-HID-003", "448": "CON-MOD-003",
    "449": "CON-HOG-003", "451": "CON-ESP-005", "452": "CON-SUP-004", "453": "CON-ESP-007", "454": "CON-ESP-011", "455": "CON-SUP-004",
    "456": "CON-BEL-003", "457": "ENE-HID-003", "458": "CON-MOD-003", "459": "CON-ESP-007",
    "481": "MOV-TRE-001", "482": "MOV-TRE-003", "483": "MOV-TRE-002", "484": "MOV-CGA-001", "485": "MOV-PAS-005", "486": "ENE-HID-013",
    "487": "HOS-TUR-002", "488": "MOV-ALM-002", "492": "MOV-PAQ-001", "493": "MOV-ALM-001",
    "511": "MED-MED-004", "512": "MED-PRD-001", "513": "MED-MED-004", "515": "MED-MED-003", "516": "MED-MED-001", "517": "TEL-TEL-004",
    "518": "TEC-INF-001", "519": "MED-MED-001",
    "521": "BNC-BAN-004", "522": "BNC-CRE-008", "523": "FIN-INV-006", "524": "FIN-SEG-004", "525": "FIN-INV-004",
    "531": "CST-INM-005", "532": "FIN-ARR-004", "533": "FIN-INV-009",
    "541": "PRO-CSL-006", "551": "FIN-HOL-003", "561": "PRO-FAC-005", "562": "ENE-AMB-002",
    "611": "EDU-CAP-005", "621": "SAL-MED-006", "622": "SAL-MED-003", "623": "SAL-BIE-004", "624": "SAL-BIE-006",
    "711": "HOS-ENT-008", "712": "HOS-ENT-005", "713": "HOS-ENT-003", "721": "HOS-HOT-001", "722": "HOS-RES-009",
    "811": "MOV-AUT-005", "812": "SCO-PER-003", "813": None, "921": None, "922": None, "923": None, "924": None, "925": None,
    "926": None, "927": None, "928": None,
}
NAICS6 = {"541211": "PRO-CTB-001", "541213": "PRO-CTB-003", "541214": "PRO-CTB-004", "541110": "PRO-LEG-001", "541310": "PRO-ARQ-001",
          "541410": "PRO-ARQ-003", "541511": "TEC-SOF-003", "541512": "TEC-SOF-003", "541513": "TEC-INF-003", "541519": "TEC-INF-003",
          "541611": "PRO-CSL-001", "541612": "PRO-RRH-002", "541613": "PRO-MKT-001", "541614": "MOV-ALM-002", "541618": "PRO-CSL-006",
          "541620": "ENE-AMB-003", "541810": "PRO-MKT-001", "541820": "PRO-MKT-005", "541850": "PRO-MKT-007", "541860": "PRO-MKT-001",
          "541870": "PRO-MKT-006", "541910": "PRO-CSL-005", "541921": "SCO-PER-001", "541922": "SCO-PER-001", "541930": "PRO-RRH-005",
          "541940": "SCO-MAS-001", "561311": "PRO-RRH-001", "561312": "PRO-RRH-001", "561320": "PRO-RRH-002", "561330": "PRO-RRH-002",
          "561422": "PRO-RRH-003", "561612": "PRO-FAC-001", "561621": "EQP-SEG-002", "561710": "PRO-FAC-003", "561720": "PRO-FAC-002",
          "561730": "SCO-HGR-006", "561510": "HOS-TUR-001", "561520": "HOS-TUR-002", "561920": "HOS-EVE-001", "722511": "HOS-RES-001",
          "722513": "HOS-RES-003", "722515": "HOS-RES-006", "722410": "HOS-RES-007", "722320": "HOS-EVE-003", "722310": "HOS-RES-008",
          "721110": "HOS-HOT-001", "713940": "HOS-DEP-001", "621210": "SAL-DEN-002", "621511": "SAL-DIA-001", "621512": "SAL-DIA-002",
          "621111": "SAL-MED-001", "622110": "SAL-MED-003", "611110": "EDU-BAS-005", "611310": "EDU-SUP-002", "611630": "EDU-CAP-001",
          "611430": "EDU-CAP-002", "624410": "EDU-BAS-001", "531210": "CST-INM-002", "531311": "CST-INM-003", "531312": "CST-INM-003",
          "531120": "CST-ARR-002", "531130": "CST-ARR-006", "531110": "CST-ARR-004", "236115": "CST-EDI-001", "236116": "CST-EDI-001",
          "236117": "CST-EDI-001", "236210": "CST-EDI-003", "236220": "CST-EDI-005", "237310": "CST-INF-001", "238210": "CST-ESO-001",
          "238220": "CST-ESO-002", "238910": "CST-ESO-005", "484121": "MOV-CGA-001", "484122": "MOV-CGA-002", "484210": "MOV-CGA-004",
          "488510": "MOV-CEX-002", "493110": "MOV-ALM-001", "493120": "MOV-ALM-004", "524210": "FIN-SEG-002", "523930": "FIN-INV-002",
          "522320": "TEC-FTC-001", "522390": "BNC-CRE-008", "523920": "FIN-INV-006", "524126": "FIN-SEG-001", "524113": "FIN-SEG-008",
          "524114": "FIN-SEG-007", "517311": "TEL-TEL-006", "517312": "TEL-TEL-006", "518210": "TEC-INF-001", "511210": "TEC-SOF-001",
          "513210": "TEC-SOF-001", "454110": "CON-ESP-011", "445110": "CON-SUP-001", "445120": "CON-SUP-003", "446110": "SAL-FAR-003",
          "447110": "ENE-HID-003", "447190": "ENE-HID-003", "441110": "MOV-AUT-001", "441120": "MOV-AUT-002", "441310": "MOV-AUT-003",
          "811111": "MOV-AUT-005", "811192": "MOV-AUT-006", "532111": "MOV-AUT-007", "812111": "SCO-EST-001", "812112": "SCO-EST-001",
          "812210": "SCO-FUN-001", "812310": "SCO-LAV-001", "812320": "SCO-LAV-002", "812332": "SCO-LAV-003", "812910": "SCO-MAS-002",
          "311811": "ALB-PAN-001", "311812": "ALB-PAN-003", "311830": "ALB-NIX-003", "311611": "ALB-CAR-001", "311612": "ALB-CAR-002",
          "311613": "ALB-CAR-002", "311511": "ALB-LAC-001", "311513": "ALB-LAC-002", "312111": "ALB-BEB-001", "312112": "ALB-BEB-002",
          "312113": "ALB-BEB-008", "312120": "ALB-BEB-003", "312130": "ALB-BEB-005", "312140": "ALB-BEB-004", "312230": "ALB-PRO-009",
          "325412": "SAL-FAR-001", "325510": "MAN-QUI-005", "325611": "MAN-QUI-002", "325612": "MAN-QUI-002", "325620": "MAN-PCP-001",
          "325120": "MAN-QUI-007", "322211": "MAN-EMP-001", "322212": "MAN-EMP-001", "561910": "MAN-EMP-004", "326199": "MAN-PLA-001",
          "331110": "MAN-MET-005", "331511": "MAN-MET-001", "332710": "MAN-MET-002", "332312": "MAN-MET-003", "336390": "MAN-AUT-001",
          "336111": "MOV-AUT-012", "336411": "MAN-AER-001", "339112": "SAL-EQM-001", "339113": "SAL-EQM-011", "339116": "SAL-DEN-003",
          "339115": "SAL-EQM-004", "333415": "EQP-CLI-001", "333921": "EQP-TVA-001", "922160": None, "562111": "ENE-AMB-002",
          "562920": "ENE-AMB-001", "221310": "ENE-AGU-001", "221320": "ENE-AGU-002", "221114": "ENE-REN-001", "221115": "ENE-REN-002",
          "221210": "ENE-HID-004", "211120": "ENE-HID-001", "213111": "ENE-SPE-002", "213112": "ENE-SPE-001", "212221": "ENE-MIN-008",
          "212222": "ENE-MIN-008", "212312": "ENE-MIN-001", "212321": "ENE-MIN-001"}


def plano(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


REGLAS_C = [(ind, re.compile(plano(rx).replace("\\b", r"\b")), tag) for ind, rx, tag in REGLAS]


def generico(tag_nombre):
    return bool(re.match(r"^(otr[oa]s?|holding)\b", plano(tag_nombre)))


def asignar(f, tags):
    ind = (f.get("li_industria") or "").strip()
    texto = plano(" ".join([f.get("li_nombre") or f.get("nombre") or "", f.get("li_descripcion") or "", ind]))
    naics = [c for c in re.split(r"[ ,;]+", f.get("naics") or "") if c.isdigit()]
    por_regla = None
    for alcance, rx, tag in REGLAS_C:
        if (alcance == "*" or ind in alcance) and rx.search(texto):
            por_regla = (tag, rx.pattern)
            break
    if ind:
        if ind in MAPA and MAPA[ind] is None:
            return None, "no es empresa", f"LinkedIn: {ind}"
        base = MAPA.get(ind)
        if por_regla:
            return por_regla[0], "alta" if not generico(tags[por_regla[0]][4]) else "media", f"palabras: {por_regla[1][:40]}"
        if base:
            return base, "baja" if generico(tags[base][4]) else "media", f"LinkedIn: {ind}"
    # sin industria de LinkedIn (o una que el mapa no tiene): NAICS de Apollo
    for c in naics:
        if c in NAICS6:
            t = NAICS6[c]
            if t is None:
                return None, "no es empresa", f"NAICS {c}"
            if por_regla:
                return por_regla[0], "media", f"palabras: {por_regla[1][:40]}"
            return t, "media" if not generico(tags[t][4]) else "baja", f"NAICS {c}"
    for c in naics:                                    # NAICS de 4 o 5 dígitos: el tag más común de sus subclases
        if 4 <= len(c) <= 5:
            subs = [t for k, t in NAICS6.items() if k.startswith(c)]
            if subs:
                t = collections.Counter(subs).most_common(1)[0][0]
                if t is None:
                    return None, "no es empresa", f"NAICS {c}"
                unico = len(set(subs)) == 1
                if por_regla:
                    return por_regla[0], "media", f"palabras: {por_regla[1][:40]}"
                return t, "media" if unico and not generico(tags[t][4]) else "baja", f"NAICS {c}"
    for c in naics:
        if c[:3] in NAICS3:
            t = NAICS3[c[:3]]
            if t is None:
                return None, "no es empresa", f"NAICS {c}"
            if por_regla:
                return por_regla[0], "media", f"palabras: {por_regla[1][:40]}"
            return t, "baja", f"NAICS {c[:3]}"
    if por_regla:
        return por_regla[0], "baja", f"palabras: {por_regla[1][:40]}"
    return None, "sin datos", ""


STOP = set("de la el los las y o en con por para que se un una del al su sus es sin como mas o sobre entre a lo ya cada no "
           "periodo empresa negocio total numero monto cliente clientes ingreso ingresos costo costos venta ventas promedio".split())


def tokens(t):
    return {w for w in re.findall(r"[a-z]{4,}", plano(t)) if w not in STOP}


def drivers_por_tag(tags, kpis):
    """Hasta 6 KPIs del sector de cada tag, los que más palabras comparten con la definición del tag."""
    por_sector = collections.defaultdict(list)
    for k in kpis:
        por_sector[k[0]].append(k)
    salida = {}
    for tid, t in tags.items():
        sector = SECTOR_KPI.get(tid[:3])
        cand = por_sector.get(sector, [])
        nombre = tokens(" ".join([t[3], t[4], t[8]]))           # industria, tag y sinónimos: lo que el negocio es
        defin = tokens(" ".join([t[5], t[6]]))                   # definición e incluye
        punt = []
        for k in cand:
            kt = tokens(" ".join([k[3], k[4], k[6]]))
            fuerte = len(nombre & kt)
            if fuerte:                                           # sin palabra del nombre en común, no es su driver
                punt.append((3 * fuerte + len(defin & kt), k[4]))
        punt.sort(key=lambda x: -x[0])
        nombres = []
        for _, n in punt:
            if n not in nombres:
                nombres.append(n)
            if len(nombres) == 6:
                break
        if len(nombres) < 3:                       # sin parecido claro: los generales que aplican a todos
            for n in ("Clientes (activos)", "Ticket promedio", "Clientes (nuevos)"):
                if n not in nombres and any(k[4] == n for k in por_sector.get("General", [])):
                    nombres.append(n)
        salida[tid] = nombres
    return salida


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--catalogo", required=True)
    p.add_argument("--csv", nargs="+", required=True)
    p.add_argument("--salida", default="industry_tags.csv")
    a = p.parse_args()
    cat = json.load(open(a.catalogo, encoding="utf-8"))
    tags = {t[0]: t for t in cat["industry_tags"]["filas"]}
    faltan = sorted({t for t in list(MAPA.values()) + [r[2] for r in REGLAS] + list(NAICS3.values()) + list(NAICS6.values())
                     if t and t not in tags})
    if faltan:
        sys.exit(f"tags que no existen en el catálogo: {faltan}")
    drivers = drivers_por_tag(tags, cat["kpis"])
    vistos, filas = set(), []
    cuenta = collections.Counter()
    sectores = collections.Counter()
    for ruta in a.csv:
        for f in csv.DictReader(open(ruta, encoding="utf-8")):
            d = (f.get("dominio") or "").strip().lower()
            if not d or d in vistos or f.get("li_estado") not in ("ok", None, ""):
                continue
            vistos.add(d)
            tid, conf, porque = asignar(f, tags)
            cuenta[conf] += 1
            t = tags.get(tid)
            if t:
                sectores[t[2]] += 1
            filas.append({"dominio": d, "nombre": f.get("li_nombre") or f.get("nombre") or "", "industry_tag_id": tid or "",
                          "industry_tag": t[4] if t else "", "sector": t[2] if t else "", "industria": t[3] if t else "",
                          "ruta": t[1] if t else "", "confianza": conf, "regla": porque,
                          "drivers": " | ".join(drivers.get(tid, [])) if tid else "", "li_industria": f.get("li_industria") or ""})
    with open(a.salida, "w", newline="", encoding="utf-8") as s:
        w = csv.DictWriter(s, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)
    print(f"{len(filas)} empresas → {a.salida}")
    for k, v in cuenta.most_common():
        print(f"  {k}: {v} ({100 * v / len(filas):.1f}%)")
    print("por sector:", ", ".join(f"{k} {v}" for k, v in sectores.most_common()))


if __name__ == "__main__":
    main()
