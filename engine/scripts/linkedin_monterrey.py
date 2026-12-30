"""Empresas de Monterrey desde Apollo + LinkedIn (vía Monid), de la más grande a la más chica.

Tres pasos, cada uno con su tope de gasto:

  1) listar     Apollo busca empresas con sede en Monterrey y su zona, por rango de empleados (de 10,001+ hacia
                abajo). 100 empresas por llamada a US$0.026. Escribe empresas_mty.csv (nombre, dominio, LinkedIn,
                logo, teléfono, año de fundación…). No toca Supabase.
       python scripts/linkedin_monterrey.py listar --presupuesto 5

  2) enriquecer EveryInfra lee la página de LinkedIn de cada una (US$0.0006): industria, descripción, empleados,
                logo y sede. Agrega esas columnas al mismo CSV. No toca Supabase.
       python scripts/linkedin_monterrey.py enriquecer --presupuesto 20

  3) guardar    Las que ya están en el directorio (mismo dominio) reciben logo, industria y descripción, como con
                enriquecer_linkedin.py. Las que no están van a la tabla empresas_linkedin (migración 0004) para
                decidir después si entran al buscador.
       python scripts/linkedin_monterrey.py guardar

Variables: MONID_API_KEY, SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY (la de guardar), igual que enriquecer_linkedin.py.
"""
import argparse
import asyncio
import csv
import os
import sys
import time

import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enriquecer_linkedin as L  # noqa: E402

CSV_POR_OMISION = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "empresas_mty.csv")

# Apollo junta las ubicaciones con "o". Sedes en la zona metropolitana de Monterrey.
CIUDADES = ["Monterrey, Mexico", "San Pedro Garza Garcia, Mexico", "San Nicolas de los Garza, Mexico",
            "Apodaca, Mexico", "Guadalupe, Nuevo Leon, Mexico", "Santa Catarina, Nuevo Leon, Mexico",
            "General Escobedo, Mexico", "Garcia, Nuevo Leon, Mexico", "Juarez, Nuevo Leon, Mexico",
            "Santiago, Nuevo Leon, Mexico", "Cadereyta Jimenez, Mexico", "Pesqueria, Mexico", "Cienega de Flores, Mexico"]

# De la más grande a la más chica: si el dinero se acaba, lo que queda fuera son las chicas.
RANGOS = ["10001,1000000", "5001,10000", "1001,5000", "501,1000", "201,500", "101,200", "51,100", "21,50", "11,20", "1,10"]

COLUMNAS = ["dominio", "nombre", "linkedin_url", "rango", "telefono", "fundada", "naics", "ingresos", "logo_apollo",
            "apollo_id",
            # paso 2
            "li_estado", "li_nombre", "li_industria", "li_descripcion", "li_empleados", "li_logo", "li_sede", "li_sitio",
            # paso 3
            "guardado"]


def leer_csv(ruta: str) -> list[dict]:
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8") as f:
        return [{c: r.get(c, "") for c in COLUMNAS} for r in csv.DictReader(f)]


def escribir_csv(ruta: str, filas: list[dict]):
    tmp = ruta + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS)
        w.writeheader()
        w.writerows(filas)
    os.replace(tmp, ruta)          # si se corta a la mitad, el CSV anterior queda entero


def _sin_dinero(a) -> bool:
    return bool(a.presupuesto) and L.GASTO[0] >= a.presupuesto


# ------------------------------------------------------------------ 1) listar
async def cmd_listar(a):
    filas = leer_csv(a.csv)
    vistas = {f["dominio"] or f["apollo_id"] for f in filas}
    rangos = a.rangos.split(";") if a.rangos else RANGOS
    ciudades = [c.strip() for c in a.ciudades.split(";")] if a.ciudades else CIUDADES
    async with httpx.AsyncClient() as cli:
        for rango in rangos:
            pagina, nuevas, total = 1, 0, None
            while True:
                if _sin_dinero(a):
                    print(f"Se llegó al tope de US${a.presupuesto:.2f}.")
                    break
                entrada = {"queryParams": {"organization_locations[]": ciudades,
                                           "organization_num_employees_ranges[]": [rango],
                                           "per_page": 100, "page": pagina}}
                d = await L.correr_endpoint(cli, "apollo", "/mixed_companies/search", entrada)
                salida = d.get("output") or {}
                orgs = (salida.get("organizations") or []) + (salida.get("accounts") or [])
                pag = salida.get("pagination") or {}
                total = pag.get("total_entries", total)
                for o in orgs:
                    dom = (o.get("primary_domain") or L.dominio_de(o.get("website_url") or "") or "").lower()
                    clave = dom or o.get("id")
                    if not clave or clave in vistas:
                        continue
                    vistas.add(clave)
                    nuevas += 1
                    filas.append({c: "" for c in COLUMNAS} | {
                        "dominio": dom, "nombre": o.get("name") or "",
                        "linkedin_url": (o.get("linkedin_url") or "").replace("http://", "https://"),
                        "rango": rango.replace(",", "-"), "telefono": o.get("sanitized_phone") or o.get("phone") or "",
                        "fundada": o.get("founded_year") or "", "naics": " ".join(o.get("naics_codes") or []),
                        "ingresos": o.get("organization_revenue") or "", "logo_apollo": o.get("logo_url") or "",
                        "apollo_id": o.get("id") or ""})
                escribir_csv(a.csv, filas)
                if not orgs or pagina >= min(pag.get("total_pages") or 1, 500):
                    break
                pagina += 1
            print(f"  {rango.replace(',', '-'):>14} empleados: {total or 0:>6} en Apollo · {nuevas:>5} nuevas · "
                  f"gastado US${L.GASTO[0]:.2f}", flush=True)
            if _sin_dinero(a):
                break
    con_li = sum(1 for f in filas if f["linkedin_url"])
    print(f"\n{len(filas)} empresas en {a.csv} ({con_li} con página de LinkedIn). Gastado: US${L.GASTO[0]:.2f}.")


# ------------------------------------------------------------------ 2) enriquecer
async def cmd_enriquecer(a):
    filas = leer_csv(a.csv)
    if not filas:
        sys.exit(f"No hay empresas en {a.csv}: corre primero «listar».")
    orden = {r.replace(",", "-"): i for i, r in enumerate(RANGOS)}
    pendientes = [f for f in filas if f["linkedin_url"] and (a.repetir or not f["li_estado"] or f["li_estado"].startswith("error"))]
    pendientes.sort(key=lambda f: orden.get(f["rango"], 99))
    if a.limite:
        pendientes = pendientes[:a.limite]
    print(f"{len(pendientes)} por leer en LinkedIn (avisa cada 25)", flush=True)
    sem, hechas, parar = asyncio.Semaphore(a.concurrencia), {"ok": 0, "error": 0}, asyncio.Event()

    async with httpx.AsyncClient() as cli:
        async def una(f):
            async with sem:
                if _sin_dinero(a):
                    parar.set()
                if parar.is_set():
                    return
                try:
                    d = await L.correr_endpoint(cli, "everyinfra", "/linkedin/company_profile",
                                                {"body": {"company": f["linkedin_url"]}})
                    regs = L.resultados(d)
                    if not regs:
                        f["li_estado"] = "sin_resultados"
                    else:
                        r, fi = regs[0], L.ficha(regs[0])
                        sede = r.get("headquarters") if isinstance(r.get("headquarters"), str) else L._texto(r.get("headquarters"))
                        f.update(li_estado="ok", li_nombre=fi["nombre"], li_industria=fi["industria"],
                                 li_descripcion=fi["descripcion"], li_empleados=fi["empleados"], li_logo=fi["logo"],
                                 li_sede=sede or "", li_sitio=fi["sitio"])
                        if not f["dominio"] and fi["sitio"]:
                            f["dominio"] = L.dominio_de(fi["sitio"])
                    hechas["ok"] += 1
                except RuntimeError as e:
                    f["li_estado"] = f"error: {str(e)[:80]}"
                    hechas["error"] += 1
                n = hechas["ok"] + hechas["error"]
                if n % 25 == 0:
                    escribir_csv(a.csv, filas)
                    print(f"  {n}/{len(pendientes)}  leídas {hechas['ok']} · error {hechas['error']} · "
                          f"gastado US${L.GASTO[0]:.2f}", flush=True)

        await asyncio.gather(*[una(f) for f in pendientes])
    escribir_csv(a.csv, filas)
    if parar.is_set():
        print(f"\nSe llegó al tope de US${a.presupuesto:.2f}; vuelve a correr para seguir con las que faltan.")
    print(f"Listo. Gastado: US${L.GASTO[0]:.2f}. Revisa {a.csv}.")


# ------------------------------------------------------------------ 3) guardar
async def en_directorio(sb, dominios: list[str]) -> dict[str, dict]:
    """{dominio: fila de directorio_marcas} de los que ya están."""
    hay = {}
    for i in range(0, len(dominios), 150):
        trozo = dominios[i:i + 150]
        r = await sb.get(f"{L.SB_URL}/rest/v1/directorio_marcas", headers=L.SB_HEADERS, timeout=60,
                         params={"select": "dominio,logo_estado,descripcion", "dominio": f"in.({','.join(trozo)})"})
        r.raise_for_status()
        hay.update({x["dominio"]: x for x in r.json()})
    return hay


async def _insertar(sb, nuevas: list[dict]):
    nuevas = list({d["dominio"]: d for d in nuevas}.values())     # un dominio repetido en el lote tumba el upsert
    for i in range(0, len(nuevas), 200):
        r = await sb.post(f"{L.SB_URL}/rest/v1/empresas_linkedin", json=nuevas[i:i + 200], timeout=60,
                          headers={**L.SB_HEADERS, "Content-Type": "application/json",
                                   "Prefer": "resolution=merge-duplicates,return=minimal"})
        if r.status_code == 404 or (r.status_code >= 400 and "empresas_linkedin" in r.text):
            sys.exit("Falta correr supabase/migrations/0004_empresas_linkedin.sql en Supabase (SQL editor).")
        if r.status_code >= 400:
            sys.exit(f"Supabase rechazó el lote ({r.status_code}): {r.text[:400]}\nLo guardado hasta aquí quedó; "
                     f"pégale esto a Claude.")


async def cmd_guardar(a):
    """En paralelo y guardando el avance cada 200: si se corta, al volver a correrlo sigue con las que faltan."""
    if not L.SB_URL or not L.SB_KEY:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY.")
    filas = leer_csv(a.csv)
    listas = [f for f in filas if f["dominio"] and f["li_estado"] == "ok" and (a.repetir or not f["guardado"])]
    print(f"{len(listas)} empresas leídas de LinkedIn por guardar. Revisando cuáles ya están en el directorio…", flush=True)
    limites = httpx.Limits(max_connections=a.concurrencia * 2)
    espera = httpx.Timeout(60, pool=120)        # con 8 a la vez, esperar turno de conexión no es un error
    async with httpx.AsyncClient(limits=limites, timeout=espera) as sb, \
            httpx.AsyncClient(follow_redirects=True, limits=limites, timeout=espera) as web:
        hay = await en_directorio(sb, sorted({f["dominio"] for f in listas}))
        print(f"  {sum(1 for f in listas if f['dominio'] in hay)} ya están en el directorio; "
              f"{sum(1 for f in listas if f['dominio'] not in hay)} van a empresas_linkedin. Guardando (avisa cada 200)…", flush=True)
        sem, cuenta, pendientes_insertar = asyncio.Semaphore(a.concurrencia), {"dir": 0, "nuevas": 0, "error": 0}, []
        candado = asyncio.Lock()

        async def una(f):
            async with sem:
                fi = {"nombre": f["li_nombre"], "url": f["linkedin_url"], "sitio": f["li_sitio"], "logo": f["li_logo"],
                      "industria": f["li_industria"], "descripcion": f["li_descripcion"], "empleados": f["li_empleados"]}
                try:
                    if f["dominio"] in hay:
                        await L.guardar(sb, web, {"dominio": f["dominio"], **hay[f["dominio"]]}, fi, 1.0, "ok",
                                        a.reemplazar_logos)
                        f["guardado"] = "directorio"
                        cuenta["dir"] += 1
                    else:
                        logo = await L.subir_logo(sb, web, f["dominio"], f["li_logo"]) if f["li_logo"] else None
                        pendientes_insertar.append((f, {
                            "dominio": f["dominio"], "nombre": f["li_nombre"] or f["nombre"],
                            "linkedin_url": f["linkedin_url"] or None, "logo_url": logo,
                            "industria": f["li_industria"] or None,
                            "descripcion": L.descripcion_corta(f["li_descripcion"]) if f["li_descripcion"] else None,
                            "empleados": f["li_empleados"] or None, "rango_apollo": f["rango"] or None,
                            "sede": f["li_sede"] or None, "telefono": f["telefono"] or None,
                            "fundada": int(f["fundada"]) if str(f["fundada"]).isdigit() else None,
                            "apollo_id": f["apollo_id"] or None,
                            "actualizado": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}))
                        cuenta["nuevas"] += 1
                except (httpx.HTTPError, ValueError) as e:
                    cuenta["error"] += 1
                    if cuenta["error"] <= 3:
                        print(f"    error en {f['dominio']}: {type(e).__name__} {str(e)[:120]}", flush=True)
                n = cuenta["dir"] + cuenta["nuevas"] + cuenta["error"]
                if n % 200 == 0:
                    async with candado:
                        lote = pendientes_insertar[:]
                        del pendientes_insertar[:len(lote)]
                        await _insertar(sb, [d for _, d in lote])
                        for fila, _ in lote:
                            fila["guardado"] = "empresas_linkedin"
                        escribir_csv(a.csv, filas)
                    print(f"  {n}/{len(listas)}  directorio {cuenta['dir']} · nuevas {cuenta['nuevas']} · "
                          f"error {cuenta['error']}", flush=True)

        await asyncio.gather(*[una(f) for f in listas])
        await _insertar(sb, [d for _, d in pendientes_insertar])
        for fila, _ in pendientes_insertar:
            fila["guardado"] = "empresas_linkedin"
    escribir_csv(a.csv, filas)
    print(f"\nListo. Ya estaban en el directorio: {cuenta['dir']} (se les puso logo, industria y descripción).")
    print(f"No estaban: {cuenta['nuevas']} → tabla empresas_linkedin. Errores: {cuenta['error']} "
          f"(vuelve a correr guardar para reintentarlos).")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    for nombre in ("listar", "enriquecer", "guardar"):
        c = s.add_parser(nombre)
        c.add_argument("--csv", default=CSV_POR_OMISION)
        if nombre != "guardar":
            c.add_argument("--presupuesto", type=float, default=5.0 if nombre == "listar" else 20.0,
                           help="tope de gasto en US$ de este paso")
        c.add_argument("--repetir", action="store_true")
    s.choices["listar"].add_argument("--ciudades", help="separadas por «;» (por omisión, la zona metropolitana)")
    s.choices["listar"].add_argument("--rangos", help="separados por «;», p. ej. «1001,5000;501,1000»")
    s.choices["enriquecer"].add_argument("--limite", type=int, default=0, help="cuántas (0 = todas)")
    s.choices["enriquecer"].add_argument("--concurrencia", type=int, default=4)
    s.choices["guardar"].add_argument("--reemplazar-logos", action="store_true")
    s.choices["guardar"].add_argument("--concurrencia", type=int, default=8)
    a = p.parse_args()
    if a.cmd != "guardar" and not L.MONID_KEY:
        sys.exit("Falta MONID_API_KEY.")
    asyncio.run({"listar": cmd_listar, "enriquecer": cmd_enriquecer, "guardar": cmd_guardar}[a.cmd](a))


if __name__ == "__main__":
    main()
