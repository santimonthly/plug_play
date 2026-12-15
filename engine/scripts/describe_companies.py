"""Descripciones de empresas a partir de su sitio web ("a qué se dedica").

Para cada dominio vivo en directorio_marcas:
  1. Lee la página de inicio y, si la encuentra, la de "Nosotros / Quiénes somos".
  2. Extrae título, meta descripción y el texto visible principal.
  3. Un modelo de Claude escribe 1-2 oraciones (máx. ~220 caracteres) usando SOLO ese texto.
     Si el texto no permite saber qué hace la empresa, o el sitio no le corresponde
     (dominio en venta, hosting, otro negocio), responde SIN_INFO y no se guarda nada inventado.
  4. Guarda la descripción para todas las empresas con ese dominio (también las que lo heredaron por marca).

Uso (desde engine/, con el venv activo):
  pip install -r scripts/requirements-scraper.txt
  export SUPABASE_URL=https://qvmvqvgubwnngivxusqg.supabase.co
  export SUPABASE_SERVICE_ROLE_KEY=...     # secret key (sb_secret_...) — nunca a git
  export ANTHROPIC_API_KEY=...             # console.anthropic.com — nunca a git
  python scripts/describe_companies.py --limit 50          # prueba: revisa el CSV que genera
  python scripts/describe_companies.py --concurrency 12    # todo (reanudable)

Genera descripciones_muestra.csv con lo que escribió, para revisarlo a ojo.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import os
import re
import sys
import time
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

SB_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SB_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
AK = os.environ.get("ANTHROPIC_API_KEY", "")
MODEL = os.environ.get("MONTHLY_DESC_MODEL", "claude-haiku-5-5")
UA = "MonthlyDirectoryBot/1.0 (+https://monthly.la; directorio de empresas)"
SB_HEADERS = {"apikey": SB_KEY} if SB_KEY.startswith("sb_") else {"apikey": SB_KEY, "Authorization": f"Bearer {SB_KEY}"}
MAX_TEXT = 4000
ABOUT_RE = re.compile(r"nosotros|quienes|quiénes|acerca|about|empresa|historia|conocenos|conócenos", re.I)

SYSTEM = """Escribes la descripción de una empresa para un directorio de empresas en México.
Reglas:
- Usa SOLO la información del texto del sitio web que te doy. No uses conocimiento propio ni supongas.
- 1 o 2 oraciones, máximo 220 caracteres, en español neutro, tercera persona, tiempo presente.
- Di qué hace o vende la empresa y, si el texto lo dice, a quién atiende o dónde opera.
- Nada de adjetivos de marketing (líder, mejor, innovador, de calidad, número uno), ni datos de contacto, ni precios.
- No empieces con el nombre de la empresa; empieza con el verbo (p. ej. "Fabrica…", "Distribuye…", "Ofrece…").
- Si el texto no permite saber a qué se dedica, o el sitio parece no corresponder a la empresa
  (dominio en venta, página de hosting en blanco, otro negocio distinto), responde exactamente: SIN_INFO
Responde solo con la descripción o con SIN_INFO."""


# ------------------------------------------------------------------ Supabase
async def pendientes(sb: httpx.AsyncClient, limit: int | None) -> list[dict]:
    rank = {"251 y más personas": 1, "101 a 250 personas": 2, "51 a 100 personas": 3,
            "31 a 50 personas": 4, "11 a 30 personas": 5}
    best: dict[str, dict] = {}
    start, page = 0, 1000
    while True:
        r = await sb.get(
            f"{SB_URL}/rest/v1/directorio_marcas",
            params={"select": "dominio,empresas(nombre_comercial,razon_social,actividad,tamano)",
                    "fuente": "eq.sitio_web", "logo_estado": "in.(ok,sin_logo)",
                    "descripcion_estado": "is.null", "dominio": "not.is.null"},
            headers={**SB_HEADERS, "Range": f"{start}-{start + page - 1}"}, timeout=60)
        r.raise_for_status()
        rows = r.json()
        for row in rows:
            e = row.get("empresas") or {}
            k = rank.get(e.get("tamano"), 6)
            d = row["dominio"]
            if d not in best or k < best[d]["rank"]:
                best[d] = {"dominio": d, "rank": k, "nombre": e.get("nombre_comercial") or e.get("razon_social") or "",
                           "actividad": e.get("actividad") or ""}
        if len(rows) < page:
            break
        start += page
    items = sorted(best.values(), key=lambda x: (x["rank"], x["dominio"]))
    return items[:limit] if limit else items


async def guardar(sb: httpx.AsyncClient, dominio: str, estado: str, desc: str | None) -> None:
    r = await sb.patch(
        f"{SB_URL}/rest/v1/directorio_marcas", params={"dominio": f"eq.{dominio}"},
        json={"descripcion": desc, "descripcion_estado": estado, "descripcion_fuente": "sitio_web" if desc else None,
              "descripcion_revisada": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        headers={**SB_HEADERS, "Content-Type": "application/json", "Prefer": "return=minimal"}, timeout=60)
    r.raise_for_status()


# ------------------------------------------------------------- lectura web
def texto_de(html: str) -> tuple[str, list[str]]:
    soup = BeautifulSoup(html, "html.parser")
    partes = []
    if soup.title and soup.title.string:
        partes.append("TÍTULO: " + soup.title.string.strip())
    for attrs in ({"name": "description"}, {"property": "og:description"}):
        m = soup.find("meta", attrs=attrs)
        if m and m.get("content"):
            partes.append("DESCRIPCIÓN: " + m["content"].strip())
    links = [a["href"] for a in soup.find_all("a", href=True) if ABOUT_RE.search(a.get("href", "") + " " + a.get_text(" "))]
    for t in soup(["script", "style", "noscript", "svg", "nav", "footer", "form", "iframe"]):
        t.decompose()
    for t in soup.find_all(["h1", "h2", "h3", "p", "li"]):
        s = re.sub(r"\s+", " ", t.get_text(" ")).strip()
        if 25 <= len(s) <= 400:
            partes.append(s)
    seen, out = set(), []
    for p in partes:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return "\n".join(out)[:MAX_TEXT], links


async def leer_sitio(web: httpx.AsyncClient, dominio: str) -> str | None:
    for url in (f"https://{dominio}", f"https://www.{dominio}", f"http://{dominio}"):
        try:
            r = await web.get(url, timeout=12)
        except Exception:
            continue
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", ""):
            continue
        texto, links = texto_de(r.text)
        host = urlparse(str(r.url)).netloc
        for href in links[:3]:
            u = urljoin(str(r.url), href)
            if urlparse(u).netloc != host:
                continue
            try:
                r2 = await web.get(u, timeout=10)
                if r2.status_code < 400 and "html" in r2.headers.get("content-type", ""):
                    t2, _ = texto_de(r2.text)
                    texto = (texto + "\n--- PÁGINA NOSOTROS ---\n" + t2)[:MAX_TEXT * 2]
                    break
            except Exception:
                continue
        return texto
    return None


# -------------------------------------------------------------------- Claude
async def describir(ai: httpx.AsyncClient, item: dict, texto: str) -> str | None:
    user = (f"Empresa registrada en el DENUE: {item['nombre']}\n"
            f"Actividad registrada (solo para verificar que el sitio le corresponde, NO para describir): {item['actividad']}\n"
            f"Sitio: {item['dominio']}\n\nTEXTO DEL SITIO:\n{texto}")
    for intento in range(5):
        r = await ai.post("https://api.anthropic.com/v1/messages", json={
            "model": MODEL, "max_tokens": 200, "system": SYSTEM,
            "messages": [{"role": "user", "content": user}]}, timeout=60)
        if r.status_code in (429, 500, 502, 503, 529):
            await asyncio.sleep(2 ** intento * 2)
            continue
        r.raise_for_status()
        out = "".join(b.get("text", "") for b in r.json().get("content", [])).strip().strip('"')
        if not out or "SIN_INFO" in out:
            return None
        return out[:300]
    raise RuntimeError("Claude no respondió después de 5 intentos")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--concurrency", type=int, default=12)
    ap.add_argument("--muestra", default="descripciones_muestra.csv")
    a = ap.parse_args()
    if not (SB_URL and SB_KEY and AK):
        sys.exit("Faltan SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY o ANTHROPIC_API_KEY en el entorno.")

    stats = {"ok": 0, "sin_info": 0, "sitio_caido": 0, "error": 0}
    muestra = open(a.muestra, "w", newline="", encoding="utf-8")
    w = csv.writer(muestra)
    w.writerow(["dominio", "empresa", "actividad_denue", "descripcion"])
    async with httpx.AsyncClient(headers={"User-Agent": UA, "Accept-Language": "es-MX,es;q=0.9"},
                                 follow_redirects=True, verify=False) as web, \
               httpx.AsyncClient() as sb, \
               httpx.AsyncClient(headers={"x-api-key": AK, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"}) as ai:
        items = await pendientes(sb, a.limit)
        print(f"{len(items)} sitios por describir · modelo {MODEL}")
        sem = asyncio.Semaphore(a.concurrency)
        done, t0 = 0, time.time()

        async def run(it: dict) -> None:
            nonlocal done
            async with sem:
                try:
                    texto = await leer_sitio(web, it["dominio"])
                    if not texto or len(texto) < 80:
                        await guardar(sb, it["dominio"], "sitio_caido" if texto is None else "sin_info", None)
                        stats["sitio_caido" if texto is None else "sin_info"] += 1
                    else:
                        desc = await describir(ai, it, texto)
                        await guardar(sb, it["dominio"], "ok" if desc else "sin_info", desc)
                        stats["ok" if desc else "sin_info"] += 1
                        w.writerow([it["dominio"], it["nombre"], it["actividad"], desc or "SIN_INFO"])
                except Exception as e:
                    stats["error"] += 1
                    print(f"  error {it['dominio']}: {str(e)[:120]}")
                done += 1
                if done % 50 == 0 or done == len(items):
                    muestra.flush()
                    print(f"{done}/{len(items)} · {done / max(1, time.time() - t0):.1f}/s · {stats}")

        await asyncio.gather(*(run(it) for it in items))
    muestra.close()
    print("Listo:", stats, f"· revisa {a.muestra}")


if __name__ == "__main__":
    asyncio.run(main())
