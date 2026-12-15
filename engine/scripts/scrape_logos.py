"""Scraper de logos para el directorio de Monthly.

Para cada dominio en directorio_marcas (empresas con sitio propio) entra al sitio,
busca el logo real, lo valida, lo sube a Supabase Storage (bucket "logos") y guarda
la URL en directorio_marcas para TODAS las empresas con ese dominio (incluidas las
que heredaron el dominio de su marca).

Orden de búsqueda del logo:
  1. schema.org Organization.logo (JSON-LD)
  2. apple-touch-icon (el más grande)
  3. <img> del encabezado con "logo" en class/id/alt/src
  4. og:image (solo si parece logo: cuadrado-ish o con "logo" en la URL)
  5. <link rel="icon"> más grande / favicon.ico

Uso (desde engine/, con el venv activo):
  pip install -r scripts/requirements-scraper.txt
  export SUPABASE_URL=https://qvmvqvgubwnngivxusqg.supabase.co
  export SUPABASE_SERVICE_ROLE_KEY=...   # Settings → API Keys: secret key (sb_secret_...) o service_role legacy. NUNCA a git.
  python scripts/scrape_logos.py --limit 200          # prueba
  python scripts/scrape_logos.py --concurrency 30     # todo (se puede cortar y reanudar)

Es reanudable: salta los dominios que ya tienen logo_estado.
Respeta robots.txt y se identifica con un user-agent propio.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import re
import sys
import time
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from PIL import Image

SB_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SB_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
UA = "MonthlyDirectoryBot/1.0 (+https://monthly.la; logos para directorio de empresas)"
BUCKET = "logos"
MAX_BYTES = 2_000_000
MIN_PX = 48
TIPOS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/svg+xml": "svg",
         "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico", "image/gif": "gif"}

# Llaves nuevas (sb_secret_...) van solo en "apikey"; las legacy (eyJ...) también como Bearer.
SB_HEADERS = {"apikey": SB_KEY} if SB_KEY.startswith("sb_") else {"apikey": SB_KEY, "Authorization": f"Bearer {SB_KEY}"}


# ------------------------------------------------------------------ Supabase
async def dominios_pendientes(client: httpx.AsyncClient, limit: int | None) -> list[str]:
    """Dominios sin revisar, primero los de empresas más grandes."""
    rank = {"251 y más personas": 1, "101 a 250 personas": 2, "51 a 100 personas": 3,
            "31 a 50 personas": 4, "11 a 30 personas": 5}
    best: dict[str, int] = {}
    start, page = 0, 1000
    while True:
        r = await client.get(
            f"{SB_URL}/rest/v1/directorio_marcas",
            params={"select": "dominio,empresas(tamano)", "fuente": "eq.sitio_web",
                    "logo_estado": "is.null", "dominio": "not.is.null"},
            headers={**SB_HEADERS, "Range": f"{start}-{start + page - 1}"},
            timeout=60,
        )
        r.raise_for_status()
        rows = r.json()
        for row in rows:
            d = row["dominio"]
            t = (row.get("empresas") or {}).get("tamano")
            best[d] = min(best.get(d, 9), rank.get(t, 6))
        if len(rows) < page:
            break
        start += page
    doms = sorted(best, key=lambda d: (best[d], d))
    return doms[:limit] if limit else doms


async def guardar(client: httpx.AsyncClient, dominio: str, estado: str, origen: str | None = None,
                  data: bytes | None = None, ext: str | None = None, ctype: str | None = None) -> None:
    logo_url = None
    if data:
        path = f"{dominio}.{ext}"
        up = await client.post(
            f"{SB_URL}/storage/v1/object/{BUCKET}/{path}",
            content=data,
            headers={**SB_HEADERS, "Content-Type": ctype or "application/octet-stream", "x-upsert": "true",
                     "Cache-Control": "max-age=2592000"},
            timeout=60,
        )
        up.raise_for_status()
        logo_url = f"{SB_URL}/storage/v1/object/public/{BUCKET}/{path}"
    r = await client.patch(
        f"{SB_URL}/rest/v1/directorio_marcas",
        params={"dominio": f"eq.{dominio}"},
        json={"logo_url": logo_url, "logo_origen": origen, "logo_estado": estado,
              "logo_revisado": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        headers={**SB_HEADERS, "Content-Type": "application/json", "Prefer": "return=minimal"},
        timeout=60,
    )
    r.raise_for_status()


# ------------------------------------------------------------- extracción
def _size(sizes: str | None) -> int:
    m = re.findall(r"(\d+)x(\d+)", sizes or "")
    return max((int(a) for a, _ in m), default=0)


def candidatos(html: str, base: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    out: list[tuple[str, str]] = []

    # 1. JSON-LD
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or "")
        except Exception:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for it in items:
            if not isinstance(it, dict):
                continue
            logo = it.get("logo")
            if isinstance(logo, dict):
                logo = logo.get("url") or logo.get("contentUrl")
            if isinstance(logo, str) and logo:
                out.append((urljoin(base, logo), "schema_org"))

    # 2. apple-touch-icon (el más grande)
    touch = [l for l in soup.find_all("link", href=True) if "apple-touch-icon" in " ".join(l.get("rel", [])).lower()]
    for l in sorted(touch, key=lambda l: -_size(l.get("sizes"))):
        out.append((urljoin(base, l["href"]), "apple_touch"))

    # 3. <img> de encabezado con "logo"
    zona = soup.find("header") or soup.find("nav") or soup
    for img in zona.find_all("img"):
        src = img.get("src") or img.get("data-src") or ""
        meta = " ".join([src, " ".join(img.get("class", [])), img.get("id", "") or "", img.get("alt", "") or ""]).lower()
        if src and "logo" in meta and not src.startswith("data:"):
            out.append((urljoin(base, src), "header_img"))
            break

    # 4. og:image con pinta de logo
    og = soup.find("meta", property="og:image") or soup.find("meta", attrs={"name": "og:image"})
    if og and og.get("content") and "logo" in og["content"].lower():
        out.append((urljoin(base, og["content"]), "og_image"))

    # 5. iconos
    icons = [l for l in soup.find_all("link", href=True) if "icon" in " ".join(l.get("rel", [])).lower()
             and "apple" not in " ".join(l.get("rel", [])).lower()]
    for l in sorted(icons, key=lambda l: -_size(l.get("sizes"))):
        out.append((urljoin(base, l["href"]), "favicon"))
    out.append((urljoin(base, "/favicon.ico"), "favicon"))

    seen, uniq = set(), []
    for u, o in out:
        if u not in seen and urlparse(u).scheme in ("http", "https"):
            seen.add(u)
            uniq.append((u, o))
    return uniq


def valida_imagen(data: bytes, ctype: str, origen: str) -> bool:
    if ctype == "image/svg+xml":
        return b"<svg" in data[:2000].lower()
    try:
        im = Image.open(io.BytesIO(data))
        w, h = im.size
    except Exception:
        return False
    if min(w, h) < (32 if origen == "favicon" else MIN_PX):
        return False
    # og:image tipo banner/foto: descartar si es muy rectangular
    if origen == "og_image" and max(w, h) / max(1, min(w, h)) > 2.5:
        return False
    return True


async def permitido(client: httpx.AsyncClient, base: str) -> bool:
    try:
        r = await client.get(urljoin(base, "/robots.txt"), timeout=8)
        if r.status_code >= 400:
            return True
        rp = RobotFileParser()
        rp.parse(r.text.splitlines())
        return rp.can_fetch(UA, base)
    except Exception:
        return True


async def procesar(dominio: str, web: httpx.AsyncClient, sb: httpx.AsyncClient, stats: dict) -> None:
    html, base = None, None
    for url in (f"https://{dominio}", f"https://www.{dominio}", f"http://{dominio}"):
        try:
            r = await web.get(url, timeout=12)
            if r.status_code < 400 and "html" in r.headers.get("content-type", ""):
                html, base = r.text, str(r.url)
                break
        except Exception:
            continue
    if html is None:
        await guardar(sb, dominio, "sitio_caido")
        stats["sitio_caido"] += 1
        return
    if not await permitido(web, base):
        await guardar(sb, dominio, "bloqueado")
        stats["bloqueado"] += 1
        return
    for url, origen in candidatos(html, base)[:8]:
        try:
            r = await web.get(url, timeout=10)
        except Exception:
            continue
        ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
        if r.status_code >= 400 or ctype not in TIPOS or len(r.content) > MAX_BYTES:
            continue
        if valida_imagen(r.content, ctype, origen):
            await guardar(sb, dominio, "ok", origen, r.content, TIPOS[ctype], ctype)
            stats["ok"] += 1
            stats[origen] = stats.get(origen, 0) + 1
            return
    await guardar(sb, dominio, "sin_logo")
    stats["sin_logo"] += 1


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="máximo de dominios (para probar)")
    ap.add_argument("--concurrency", type=int, default=25)
    a = ap.parse_args()
    if not (SB_URL and SB_KEY):
        sys.exit("Falta SUPABASE_URL o SUPABASE_SERVICE_ROLE_KEY en el entorno.")

    stats = {"ok": 0, "sin_logo": 0, "sitio_caido": 0, "bloqueado": 0, "error": 0}
    limits = httpx.Limits(max_connections=a.concurrency * 2, max_keepalive_connections=a.concurrency)
    async with httpx.AsyncClient(headers={"User-Agent": UA, "Accept-Language": "es-MX,es;q=0.9"},
                                 follow_redirects=True, limits=limits, verify=False) as web, \
               httpx.AsyncClient() as sb:
        doms = await dominios_pendientes(sb, a.limit)
        print(f"{len(doms)} dominios por revisar")
        sem = asyncio.Semaphore(a.concurrency)
        done = 0
        t0 = time.time()

        async def run(d: str) -> None:
            nonlocal done
            async with sem:
                try:
                    await procesar(d, web, sb, stats)
                except Exception as e:  # un dominio raro nunca detiene el resto
                    stats["error"] += 1
                    print(f"  error {d}: {str(e)[:120]}")
                done += 1
                if done % 100 == 0 or done == len(doms):
                    rate = done / max(1, time.time() - t0)
                    print(f"{done}/{len(doms)} · {rate:.1f}/s · {stats}")

        await asyncio.gather(*(run(d) for d in doms))
    print("Listo:", stats)


if __name__ == "__main__":
    asyncio.run(main())
