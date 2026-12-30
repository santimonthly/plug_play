"""Logo, industria y "a qué se dedica" de cada empresa del directorio, desde LinkedIn, por medio de Monid.

Monid es un catálogo de APIs de datos con una sola cuenta y saldo: se busca el endpoint que hace falta
(por ejemplo, el perfil de empresa de LinkedIn), se revisa qué pide y se corre. Este script hace esos
pasos y guarda lo que encuentra en Supabase, en directorio_marcas (una fila por dominio).

Uso (desde engine/, con el venv activo):
  export MONID_API_KEY=monid_live_...            # app.monid.ai → API keys. Nunca a git.
  export SUPABASE_URL=https://qvmvqvgubwnngivxusqg.supabase.co
  export SUPABASE_SERVICE_ROLE_KEY=...           # solo para leer el directorio y guardar

  1) Buscar en Monid el endpoint de perfiles de empresa de LinkedIn:
       python scripts/enriquecer_linkedin.py buscar "linkedin company profile"
  2) Ver qué pide el que elijas:
       python scripts/enriquecer_linkedin.py ver <proveedor> <endpoint>
  3) Probarlo con UNA empresa y ver lo que regresa (no guarda nada):
       python scripts/enriquecer_linkedin.py probar everyinfra /linkedin/company_profile --entrada '{"body": {"company": "{slug}"}}' --dominio cemex.com
       python scripts/enriquecer_linkedin.py probar ploid /linkedin/company --entrada '{"queryParams": {"search": "{nombre}"}}' --dominio cemex.com --nombre Cemex
  4) Correr una muestra, que se queda en linkedin_muestra.csv para revisarla a ojo:
       python scripts/enriquecer_linkedin.py correr <proveedor> <endpoint> --entrada '...' --limite 50
  5) Cuando la muestra se vea bien, guardar en Supabase:
       python scripts/enriquecer_linkedin.py correr <proveedor> <endpoint> --entrada '...' --guardar

En --entrada, {nombre} se cambia por el nombre comercial, {razon_social} por la razón social, {dominio} por el
dominio, {slug} por lo que va antes del .com (una suposición del nombre corto en LinkedIn) y {linkedin} por
https://www.linkedin.com/company/{slug}/. La entrada va como la pide el endpoint: dentro de "body" o de "queryParams".

Lo recomendado: primero EveryInfra con {slug} (barato) y, para las que no coincidan, Ploid buscando por nombre:
       python scripts/enriquecer_linkedin.py correr everyinfra /linkedin/company_profile --entrada '{"body": {"company": "{slug}"}}' \
           --respaldo ploid /linkedin/company --entrada-respaldo '{"queryParams": {"search": "{nombre}"}}' --limite 50

Para no ponerle a una empresa los datos de otra, solo se acepta un resultado si el sitio web que trae
LinkedIn es el mismo dominio de la empresa, o si no trae sitio y el nombre se parece mucho. Lo demás
queda como "sin_match" y no se guarda.

Antes de correrlo con todo el directorio, revisa las condiciones de uso de LinkedIn y del proveedor que
elijas en Monid: estos datos se van a mostrar en una página pública.

Lo que se guarda (columnas nuevas, ver supabase/migrations/0002_linkedin.sql):
  linkedin_url, linkedin_industria, linkedin_descripcion, linkedin_empleados, linkedin_estado,
  linkedin_confianza, linkedin_revisado. El logo de LinkedIn se sube al bucket "logos" y reemplaza al
  logo actual solo si la empresa no tiene uno bueno (logo_estado distinto de "ok"), salvo con --reemplazar-logos.
  La descripción de LinkedIn, recortada a 1-2 oraciones, entra como "a qué se dedica" solo si la empresa no tiene una.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import sys
import time
import unicodedata
from urllib.parse import urlparse

import httpx

MONID = "https://api.monid.ai/v1"
MONID_KEY = os.environ.get("MONID_API_KEY", "")
SB_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SB_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
SB_HEADERS = {"apikey": SB_KEY} if SB_KEY.startswith("sb_") else {"apikey": SB_KEY, "Authorization": f"Bearer {SB_KEY}"}
BUCKET = "logos"
TERMINADOS = {"succeeded", "success", "completed", "complete", "done", "finished", "failed", "error", "errored",
              "timed_out", "cancelled", "canceled", "stopped", "aborted"}
BLOQUEADOS = {"blocked", "rejected", "denied", "forbidden"}
FALLIDOS = {"failed", "error", "errored", "timed_out", "cancelled", "canceled", "stopped", "aborted"}

# nombres de campo que suelen usar los scrapers de LinkedIn para cada dato
CAMPOS = {
    "nombre": ["name", "companyName", "company_name", "title"],
    "url": ["linkedinUrl", "linkedin_url", "url", "companyUrl", "company_url", "profileUrl"],
    "slug": ["universal_name", "universalName", "universal_name_id", "slug"],
    "sitio": ["website", "websiteUrl", "website_url", "companyWebsite", "site"],
    "logo": ["logo_url", "logoUrl", "logo", "logoResolutionResult", "profilePicture", "image", "companyLogo"],
    "industria": ["industry", "industries", "industryName", "industryV2"],
    "descripcion": ["description", "about", "tagline", "summary", "overview"],
    "empleados": ["employee_count_range", "employeeCountRange", "staffCountRange", "companySize", "employee_count",
                  "employeeCount", "staffCount", "employees_count", "size"],
}


# ------------------------------------------------------------------ Monid
def _monid_headers():
    if not MONID_KEY:
        sys.exit("Falta MONID_API_KEY (app.monid.ai → API keys).")
    return {"Authorization": f"Bearer {MONID_KEY}", "Content-Type": "application/json"}


async def monid(cli: httpx.AsyncClient, metodo: str, ruta: str, cuerpo: dict | None = None) -> tuple[int, dict]:
    for intento in range(4):   # la red se cae un momento: se espera y se reintenta antes de dar la empresa por perdida
        try:
            r = await cli.request(metodo, f"{MONID}{ruta}", json=cuerpo, headers=_monid_headers(),
                                  timeout=httpx.Timeout(45, connect=10))
            break
        except httpx.TransportError:
            if intento == 3:
                raise
            print(f"    (sin respuesta de Monid; reintento {intento + 1} de 3)", flush=True)
            await asyncio.sleep((5, 15, 30)[intento])
    try:
        datos = r.json()
    except ValueError:
        datos = {"texto": r.text[:500]}
    if r.status_code == 402:
        sys.exit("Monid dice que no hay saldo suficiente (402). Recarga en app.monid.ai.")
    if r.status_code in (401, 403):
        sys.exit(f"Monid rechazó la llave o el workspace ({r.status_code}): {datos}")
    return r.status_code, datos


def _id_de_corrida(d: dict) -> str | None:
    for k in ("runId", "run_id", "id"):
        if isinstance(d.get(k), str):
            return d[k]
    if isinstance(d.get("run"), dict):
        return _id_de_corrida(d["run"])
    return None


def _estado(d: dict) -> str:
    for k in ("status", "state"):
        if isinstance(d.get(k), str):
            return d[k].lower()
    if isinstance(d.get("run"), dict):
        return _estado(d["run"])
    return ""


GASTO = [0.0]          # US$ cobrados por Monid en esta corrida (lo que reporta cada consulta)


def _costo(d: dict) -> float:
    try:
        return float((d.get("cost") or {}).get("value") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0.0


async def correr_endpoint(cli, proveedor: str, endpoint: str, entrada: dict, espera: int = 90) -> dict:
    """Corre el endpoint y espera el resultado (si Monid lo deja corriendo, consulta hasta que termine)."""
    for intento in range(4):          # 429/5xx: el proveedor está saturado; se espera y se reintenta
        codigo, d = await monid(cli, "POST", "/run", {"provider": proveedor, "endpoint": endpoint, "input": entrada})
        if codigo not in (429, 500, 502, 503, 504):
            break
        print(f"    (Monid respondió {codigo} con {proveedor}; espero y reintento)", flush=True)
        await asyncio.sleep(5 * (intento + 1))
    if codigo == 404:                  # el proveedor no encontró la empresa: no es un error, es "sin resultados"
        return {}
    if codigo >= 400 and codigo != 408:
        raise RuntimeError(f"Monid {codigo}: {d.get('message') or d}")
    run_id, inicio = _id_de_corrida(d), time.time()
    while run_id and _estado(d) not in TERMINADOS | BLOQUEADOS and time.time() - inicio < espera:
        await asyncio.sleep(3)
        codigo, d = await monid(cli, "GET", f"/runs/{run_id}")
    if _estado(d) in BLOQUEADOS:
        motivo = next((str(d.get(k)) for k in ("reason", "blockedReason", "error", "message") if d.get(k)), "sin motivo")
        sys.exit(f"\nMonid BLOQUEÓ la corrida ({motivo[:200]}). Es de la cuenta, no de la empresa: revisa en app.monid.ai\n"
                 f"el saldo y el límite de gasto de la llave o del workspace. Lo ya terminado quedó guardado.")
    GASTO[0] += _costo(d)
    if _estado(d) in FALLIDOS:
        raise RuntimeError(f"la corrida terminó en {_estado(d)}: {str(d)[:300]}")
    if run_id and _estado(d) not in TERMINADOS:   # no dejarla como "sin resultados": se reintenta en otra corrida
        raise RuntimeError(f"{proveedor} no terminó en {espera} s (estado: {_estado(d) or '?'})")
    return d


def resultados(d) -> list[dict]:
    """Los registros que regresó la corrida, sin importar cómo los envuelva el proveedor."""
    if isinstance(d, list):
        return [x for x in d if isinstance(x, dict)]
    if not isinstance(d, dict):
        return []
    for k in ("output", "result", "results", "data", "element", "items", "dataset", "records"):
        if k in d:
            r = resultados(d[k])
            if r:
                return r
    if isinstance(d.get("run"), dict):
        r = resultados(d["run"])
        if r:
            return r
    return [d] if any(k in d for k in CAMPOS["nombre"] + CAMPOS["industria"]) else []


# ------------------------------------------------------------------ leer lo que regresa
def _buscar(d, nombres: list[str]):
    if isinstance(d, dict):
        for n in nombres:
            if n in d and d[n] not in (None, "", [], {}):
                return d[n]
        for v in d.values():
            if isinstance(v, (dict, list)):
                r = _buscar(v, nombres)
                if r not in (None, "", [], {}):
                    return r
    elif isinstance(d, list):
        for v in d[:5]:
            r = _buscar(v, nombres)
            if r not in (None, "", [], {}):
                return r
    return None


def _texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return ", ".join(_texto(x) for x in v if _texto(x))
    if isinstance(v, dict):
        for k in ("name", "localizedName", "url", "start", "value", "text"):
            if k in v:
                t = _texto(v[k])
                if "end" in v and k == "start":
                    fin = _texto(v["end"])
                    t = f"{t}-{fin}" if fin else f"{t}+"
                return t
    return ""


def _url_imagen(v) -> str:
    if isinstance(v, str):
        return v if v.startswith("http") else ""
    if isinstance(v, dict):
        for k in ("url", "src", "original", "large", "image"):
            if isinstance(v.get(k), str) and v[k].startswith("http"):
                return v[k]
        for x in v.values():
            u = _url_imagen(x)
            if u:
                return u
    if isinstance(v, list):
        for x in v:
            u = _url_imagen(x)
            if u:
                return u
    return ""


def ficha(r: dict) -> dict:
    url = _texto(r.get("url") or r.get("linkedinUrl") or "")
    if "linkedin.com" not in url:
        slug = _texto(_buscar(r, CAMPOS["slug"]))
        url = f"https://www.linkedin.com/company/{slug}/" if slug else ""
    return {
        "nombre": _texto(_buscar(r, CAMPOS["nombre"])),
        "url": url,
        "sitio": _texto(_buscar(r, CAMPOS["sitio"])),
        "logo": _url_imagen(_buscar(r, CAMPOS["logo"])),
        "industria": _texto(_buscar(r, CAMPOS["industria"])),
        "descripcion": _texto(_buscar(r, CAMPOS["descripcion"])),
        "empleados": _texto(_buscar(r, CAMPOS["empleados"])),
    }


def dominio_de(url: str) -> str:
    if not url:
        return ""
    if "//" not in url:
        url = "http://" + url
    d = (urlparse(url).hostname or "").lower()
    return d[4:] if d.startswith("www.") else d


STOP = {"sa", "de", "cv", "s", "a", "c", "v", "rl", "sapi", "sab", "the", "y", "grupo", "mexico", "méxico", "inc", "llc", "sc"}


def _tokens(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return {t for t in re.split(r"[^a-z0-9]+", s) if len(t) > 1 and t not in STOP}


def parecido(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


TERMINACIONES = ("com.mx", "net.mx", "org.mx", "com", "net", "org", "mx")


def _hermanos(a: str, b: str) -> bool:
    """El mismo nombre con terminación mexicana o global (abb.com.mx ↔ abb.com). Otros países no cuentan."""
    def partes(d):
        for t in TERMINACIONES:
            if d.endswith("." + t):
                return d[: -len(t) - 1].split(".")[-1], t
        return d, None
    (na, ta), (nb, tb) = partes(a), partes(b)
    return bool(ta and tb and na == nb and len(na) >= 2)


RUIDO_NOMBRE = re.compile(
    r"\b(s\.?\s?a\.?\s?p?\.?\s?i?\.?|de\s+c\.?\s?v\.?|s\.?\s?de\s+r\.?\s?l\.?|sapi|sab|de\s+m[eé]xico|m[eé]xico|"
    r"mexicana|oficinas?(\s+administrativas?)?|matriz|sucursal|planta(\s+productiva)?|corporativo|ced[ie]s?)\b\.?", re.I)


def busquedas(empresa: dict) -> list[str]:
    """Hasta 3 búsquedas por nombre: como viene, sin ruido (S.A. de C.V., de México, oficinas…) y el nombre del dominio."""
    crudo = (empresa.get("nombre") or "").strip()
    limpio = re.sub(r"\s+", " ", RUIDO_NOMBRE.sub(" ", crudo)).strip(" ,.-")
    base = re.sub(r"^[^a-z0-9]+", "", empresa["dominio"].split(".")[0])
    salida = []
    for b in (crudo, limpio, base):
        if b and len(b) >= 3 and b.lower() not in [x.lower() for x in salida]:
            salida.append(b)
    return salida


def estado_de(f, conf: float) -> str:
    """ok = el dominio lo confirma; revisar = solo coincide el nombre (no se publican su logo ni su descripción)."""
    return "sin_match" if not f else ("ok" if conf >= 0.95 else "revisar")


def elegir(empresa: dict, fichas: list[dict]) -> tuple[dict | None, float, str]:
    """La ficha que corresponde a la empresa, con su confianza. El dominio manda; el nombre solo si no hay sitio."""
    mejor, conf, porque = None, 0.0, "sin resultados"
    for f in fichas:
        dom = dominio_de(f["sitio"])
        if dom and empresa["dominio"] and (dom == empresa["dominio"] or dom.endswith("." + empresa["dominio"])
                                           or empresa["dominio"].endswith("." + dom)):
            return f, 1.0, "mismo dominio"
        if dom and _hermanos(dom, empresa["dominio"]):
            p = max(parecido(f["nombre"], empresa["nombre"]), parecido(f["nombre"], empresa["razon_social"]))
            if p >= 0.3:             # 3m.com.mx ↔ 3m.com: la misma marca en México y global
                return f, 0.95, f"mismo dominio en otra terminación ({dom})"
        if dom:                      # trae sitio y es otro: es otra empresa
            if conf == 0.0:
                porque = f"LinkedIn trae otro sitio ({dom})"
            continue
        p = max(parecido(f["nombre"], empresa["nombre"]), parecido(f["nombre"], empresa["razon_social"]))
        if p > conf:
            mejor, conf, porque = f, p, f"solo por nombre (LinkedIn no trae sitio); parecido {p:.0%}"
    if mejor and conf >= 0.75:
        return mejor, round(conf * 0.9, 2), porque
    return None, conf, porque


def descripcion_corta(texto: str, maximo: int = 220) -> str:
    """1 o 2 oraciones para el perfil público (la descripción de LinkedIn suele ser larga)."""
    t = re.sub(r"\s+", " ", texto or "").strip()
    if len(t) <= maximo:
        return t
    corte = t[:maximo]
    p = max(corte.rfind(". "), corte.rfind("! "), corte.rfind("? "))
    return corte[:p + 1] if p > 60 else corte.rsplit(" ", 1)[0] + "…"


# ------------------------------------------------------------------ Supabase
def _sb():
    if not SB_URL or not SB_KEY:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY.")


async def pendientes(sb: httpx.AsyncClient, limite: int | None, repetir: bool) -> list[dict]:
    rank = {"251 y más personas": 1, "101 a 250 personas": 2, "51 a 100 personas": 3,
            "31 a 50 personas": 4, "11 a 30 personas": 5}
    mejores: dict[str, dict] = {}
    inicio, pagina = 0, 1000
    params = {"select": "dominio,logo_estado,descripcion,empresas(nombre_comercial,razon_social,tamano)", "dominio": "not.is.null"}
    if not repetir:
        params["linkedin_estado"] = "is.null"
    while True:
        r = await sb.get(f"{SB_URL}/rest/v1/directorio_marcas", params=params,
                         headers={**SB_HEADERS, "Range": f"{inicio}-{inicio + pagina - 1}"}, timeout=60)
        if r.status_code == 400 and "linkedin_estado" in r.text:
            sys.exit("Falta correr supabase/migrations/0002_linkedin.sql en Supabase (SQL editor).")
        r.raise_for_status()
        filas = r.json()
        for f in filas:
            e = f.get("empresas") or {}
            if isinstance(e, list):
                e = e[0] if e else {}
            k = rank.get(e.get("tamano"), 6)
            d = f["dominio"]
            if d not in mejores or k < mejores[d]["rank"]:
                mejores[d] = {"dominio": d, "rank": k, "logo_estado": f.get("logo_estado"), "descripcion": f.get("descripcion"),
                              "nombre": e.get("nombre_comercial") or e.get("razon_social") or "",
                              "razon_social": e.get("razon_social") or ""}
        if len(filas) < pagina:
            break
        inicio += pagina
    items = sorted(mejores.values(), key=lambda x: (x["rank"], x["dominio"]))
    return items[:limite] if limite else items


async def subir_logo(sb: httpx.AsyncClient, web: httpx.AsyncClient, dominio: str, url: str) -> str | None:
    """Las URLs de imágenes de LinkedIn caducan: el logo se descarga y se guarda en el bucket propio."""
    try:
        r = await web.get(url, timeout=30, follow_redirects=True)
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/") or len(r.content) > 2_000_000:
            return None
        ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/svg+xml": "svg"}.get(
            r.headers["content-type"].split(";")[0], "png")
        ruta = f"linkedin/{dominio}.{ext}"
        s = await sb.post(f"{SB_URL}/storage/v1/object/{BUCKET}/{ruta}", content=r.content,
                          headers={**SB_HEADERS, "Content-Type": r.headers["content-type"], "x-upsert": "true"}, timeout=60)
        if s.status_code >= 300:
            return None
        return f"{SB_URL}/storage/v1/object/public/{BUCKET}/{ruta}"
    except httpx.HTTPError:
        return None


async def guardar(sb, web, empresa: dict, f: dict | None, conf: float, estado: str, reemplazar_logos: bool):
    cambios = {"linkedin_estado": estado, "linkedin_confianza": conf,
               "linkedin_revisado": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if f:
        cambios.update(linkedin_url=f["url"] or None, linkedin_industria=f["industria"] or None,
                       linkedin_descripcion=f["descripcion"] or None, linkedin_empleados=f["empleados"] or None)
    if f and estado == "ok":
        if f["descripcion"] and not empresa.get("descripcion"):
            # "a qué se dedica" del perfil público: solo si no hay una del sitio web
            cambios.update(descripcion=descripcion_corta(f["descripcion"]), descripcion_estado="ok", descripcion_fuente="linkedin")
        if f["logo"] and (reemplazar_logos or empresa.get("logo_estado") != "ok"):
            url = await subir_logo(sb, web, empresa["dominio"], f["logo"])
            if url:
                cambios.update(logo_url=url, logo_origen="linkedin", logo_estado="ok")
    r = await sb.patch(f"{SB_URL}/rest/v1/directorio_marcas", params={"dominio": f"eq.{empresa['dominio']}"}, json=cambios,
                       headers={**SB_HEADERS, "Content-Type": "application/json", "Prefer": "return=minimal"}, timeout=60)
    r.raise_for_status()


# ------------------------------------------------------------------ comandos
def entrada_para(plantilla: str, empresa: dict, slug: str | None = None) -> dict:
    corto = slug or empresa["dominio"].split(".")[0]
    valores = {"nombre": empresa["nombre"], "razon_social": empresa["razon_social"], "dominio": empresa["dominio"],
               "slug": corto, "linkedin": f"https://www.linkedin.com/company/{corto}/"}
    texto = plantilla
    for k, v in valores.items():
        texto = texto.replace("{" + k + "}", json.dumps(v)[1:-1])
    return json.loads(texto)


async def cmd_buscar(a):
    async with httpx.AsyncClient() as cli:
        _, d = await monid(cli, "POST", "/discover", {"query": a.consulta, "limit": a.limite})
    items = d.get("items") or d.get("results") or d.get("endpoints") or (d if isinstance(d, list) else [])
    if not items:
        print(json.dumps(d, ensure_ascii=False, indent=1)[:3000])
    for it in items:
        print(json.dumps(it, ensure_ascii=False)[:600])
        print()


async def cmd_ver(a):
    async with httpx.AsyncClient() as cli:
        _, d = await monid(cli, "POST", "/inspect", {"provider": a.proveedor, "endpoint": a.endpoint})
    print(json.dumps(d, ensure_ascii=False, indent=1)[:8000])


async def cmd_probar(a):
    empresa = {"dominio": a.dominio, "nombre": a.nombre or a.dominio.split(".")[0], "razon_social": a.nombre or ""}
    entrada = entrada_para(a.entrada, empresa)
    print("Entrada:", json.dumps(entrada, ensure_ascii=False))
    async with httpx.AsyncClient() as cli:
        d = await correr_endpoint(cli, a.proveedor, a.endpoint, entrada)
    print("\nLo que regresó (recortado):\n", json.dumps(d, ensure_ascii=False, indent=1)[:4000])
    fichas = [ficha(r) for r in resultados(d)]
    print(f"\nRegistros leídos: {len(fichas)}")
    for f in fichas[:3]:
        print(json.dumps(f, ensure_ascii=False, indent=1))
    elegida, conf, porque = elegir(empresa, fichas)
    print(f"\n¿Corresponde a {empresa['dominio']}? {'sí' if elegida else 'no'} ({porque}, confianza {conf:.2f})")


SOCIEDAD = {"S", "A", "B", "C", "V", "P", "I", "R", "L", "DE", "SA", "SAB", "SAPI", "CV", "RL", "SC", "SPR", "AC", "SRL"}


def _norm(t: str) -> str:
    """Razón social comparable: sin acentos ni signos y sin el tipo de sociedad al final (S.A.B. de C.V., S. de R.L.…)."""
    t = unicodedata.normalize("NFKD", (t or "").upper())
    palabras = re.sub(r"[^A-Z0-9]+", " ", "".join(c for c in t if not unicodedata.combining(c))).split()
    while len(palabras) > 1 and palabras[-1] in SOCIEDAD:
        palabras.pop()
    return " ".join(palabras)


def cargar_lista(ruta: str) -> tuple[set, set]:
    """Archivo de denue_monterrey.py: un dominio o una razón social por renglón (las razones van con «rs:»)."""
    dominios, nombres = set(), set()
    for linea in open(ruta, encoding="utf-8"):
        linea = linea.strip()
        if linea.startswith("rs:"):
            nombres.add(_norm(linea[3:]))
        elif linea:
            dominios.add(linea.lower())
    nombres.discard("")
    return dominios, nombres


async def cmd_correr(a):
    _sb()
    filas_csv = []
    async with httpx.AsyncClient() as sb, httpx.AsyncClient() as cli, httpx.AsyncClient(
            headers={"User-Agent": "MonthlyDirectoryBot/1.0 (+https://monthly.la)"}) as web:
        empresas = await pendientes(sb, 0 if a.solo else a.limite, a.repetir)
        if a.solo:
            dominios, nombres = cargar_lista(a.solo)
            empresas = [e for e in empresas if e["dominio"] in dominios or _norm(e["razon_social"]) in nombres
                        or _norm(e["nombre"]) in nombres]
            print(f"{len(empresas)} pendientes están en {os.path.basename(a.solo)}", flush=True)
            empresas = empresas[:a.limite] if a.limite else empresas
        print(f"{len(empresas)} empresas por revisar (avisa cada 10)", flush=True)
        limite = asyncio.Semaphore(a.concurrencia)
        hechas = {"ok": 0, "revisar": 0, "sin_match": 0, "error": 0, "respaldo": 0}

        parar, sin_red = asyncio.Event(), [0]

        async def una(e):
            async with limite:
                if a.presupuesto and GASTO[0] >= a.presupuesto:
                    if not parar.is_set():
                        print(f"\nSe llegó al tope de US${a.presupuesto:.2f}: no se empiezan más empresas.", flush=True)
                    parar.set()
                if parar.is_set():
                    return
                try:
                    try:
                        d = await correr_endpoint(cli, a.proveedor, a.endpoint, entrada_para(a.entrada, e))
                        f, conf, porque = elegir(e, [ficha(r) for r in resultados(d)])
                    except RuntimeError as ex:
                        f, conf, porque = None, 0.0, f"primer intento falló: {str(ex)[:120]}"
                    if estado_de(f, conf) != "ok" and a.respaldo:
                        # sin coincidencia, o solo por nombre: el respaldo busca por nombre y puede confirmar con el sitio
                        prov, endp = a.respaldo
                        hechas["respaldo"] += 1
                        f2, c2, intentos = None, 0.0, []
                        for busca in busquedas(e):  # el nombre tal cual, luego limpio, luego el del dominio
                            try:
                                d = await correr_endpoint(cli, prov, endp, entrada_para(a.entrada_respaldo, {**e, "nombre": busca}))
                                g, cg, pg = elegir(e, [ficha(r) for r in resultados(d)])
                            except RuntimeError as ex:
                                g, cg, pg = None, 0.0, f"falló: {str(ex)[:80]}"
                            intentos.append(f"«{busca}»: {pg}")
                            if g and cg > c2:
                                f2, c2 = g, cg
                            if c2 >= 0.95:
                                break
                        porque = f"{porque} → respaldo: {' | '.join(intentos)}"
                        if f2 and c2 > conf:
                            f, conf = f2, c2
                            slug = re.search(r"/company/([^/?#]+)", f["url"] or "")
                            if slug and (not f["logo"] or not f["industria"]):
                                # el respaldo dio el nombre corto real: con él, el primero trae logo e industria
                                try:
                                    d = await correr_endpoint(cli, a.proveedor, a.endpoint,
                                                              entrada_para(a.entrada, e, slug=slug.group(1)))
                                    for r in resultados(d):
                                        f3 = ficha(r)
                                        if f3["url"].rstrip("/") == f["url"].rstrip("/"):
                                            f = {**f, **{k: v for k, v in f3.items() if v}}
                                except RuntimeError:
                                    pass
                    estado = estado_de(f, conf)
                except Exception as ex:  # una empresa que falla no detiene las demás
                    f, conf, porque, estado = None, 0.0, f"{type(ex).__name__}: {str(ex)[:150]}", "error"
                    if isinstance(ex, httpx.TransportError):
                        sin_red[0] += 1
                        if sin_red[0] >= 10:   # 10 seguidas sin conexión: se cayó el internet; no tiene caso seguir
                            parar.set()
                if estado != "error":
                    sin_red[0] = 0
                hechas[estado] += 1
                filas_csv.append({"dominio": e["dominio"], "nombre": e["nombre"], "estado": estado, "porque": porque,
                                  "confianza": conf, **{f"linkedin_{k}": (f or {}).get(k, "") for k in CAMPOS}})
                if a.guardar and estado != "error":
                    await guardar(sb, web, e, f, conf, estado, a.reemplazar_logos)
                n = hechas["ok"] + hechas["revisar"] + hechas["sin_match"] + hechas["error"]
                if estado == "error" and hechas["error"] <= 3:
                    print(f"    error en {e['dominio']}: {porque[:120]}", flush=True)
                if n % 10 == 0 or n == len(empresas):
                    print(f"  {n}/{len(empresas)}  ok {hechas['ok']} · revisar (solo nombre) {hechas['revisar']} · "
                          f"sin coincidencia {hechas['sin_match']} · "
                          f"error {hechas['error']} · respaldo {hechas['respaldo']} · gastado US${GASTO[0]:.2f}", flush=True)

        await asyncio.gather(*[una(e) for e in empresas])
        if parar.is_set() and not (a.presupuesto and GASTO[0] >= a.presupuesto):
            print("\nSe detuvo: no hay conexión a internet (o Monid/Supabase no responden). Lo que ya salió quedó guardado;"
                  "\nvuelve a correr el mismo comando cuando regrese la conexión y sigue con las que faltan.")
    with open(a.csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas_csv[0]) if filas_csv else ["dominio"])
        w.writeheader()
        w.writerows(filas_csv)
    print(f"\nGastado en esta corrida: US${GASTO[0]:.2f}. Revisa {a.csv}."
          + ("" if a.guardar else " No se guardó nada en Supabase (falta --guardar)."))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    b = s.add_parser("buscar"); b.add_argument("consulta"); b.add_argument("--limite", type=int, default=10)
    v = s.add_parser("ver"); v.add_argument("proveedor"); v.add_argument("endpoint")
    pr = s.add_parser("probar"); pr.add_argument("proveedor"); pr.add_argument("endpoint")
    pr.add_argument("--entrada", required=True); pr.add_argument("--dominio", required=True); pr.add_argument("--nombre")
    c = s.add_parser("correr"); c.add_argument("proveedor"); c.add_argument("endpoint"); c.add_argument("--entrada", required=True)
    c.add_argument("--limite", type=int, default=50, help="cuántas empresas (0 = todas)")
    c.add_argument("--concurrencia", type=int, default=4)
    c.add_argument("--respaldo", nargs=2, metavar=("PROVEEDOR", "ENDPOINT"),
                   help="segundo intento para las que no coinciden (p. ej. ploid /linkedin/company, que busca por nombre)")
    c.add_argument("--entrada-respaldo", help="entrada del segundo intento")
    c.add_argument("--guardar", action="store_true", help="guardar en Supabase; sin esto solo genera el CSV")
    c.add_argument("--reemplazar-logos", action="store_true", help="usar el logo de LinkedIn aunque ya haya uno bueno")
    c.add_argument("--repetir", action="store_true", help="volver a revisar las que ya tienen linkedin_estado")
    c.add_argument("--csv", default="linkedin_muestra.csv")
    c.add_argument("--solo", help="solo las empresas de esta lista (la que arma scripts/denue_monterrey.py)")
    c.add_argument("--presupuesto", type=float, help="tope de gasto en US$: al llegar, no empieza más empresas")
    a = p.parse_args()
    if a.cmd == "correr" and a.respaldo and not a.entrada_respaldo:
        p.error("con --respaldo hace falta --entrada-respaldo")
    if a.cmd == "correr" and a.limite == 0:
        a.limite = None
    asyncio.run({"buscar": cmd_buscar, "ver": cmd_ver, "probar": cmd_probar, "correr": cmd_correr}[a.cmd](a))


if __name__ == "__main__":
    main()
