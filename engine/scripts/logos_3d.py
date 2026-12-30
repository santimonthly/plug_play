"""Logos 3D mate de Monthly: compone cada logo con código, como pide la guía (Guia_Logos_3D_mate.html).

    python scripts/logos_3d.py logos_fuente logos_3d            # todos los de la carpeta
    python scripts/logos_3d.py logos_fuente logos_3d --tanda 100 # de 100 en 100, con hoja de revisión por tanda

Por cada logo original (PNG o JPG, como llega de LinkedIn) entrega un PNG 1024x1024 transparente con:
  - círculo de radio 452 centrado en (512, 492), del color de la marca, con luz desde arriba a la izquierda,
    brillo suave arriba y sombra suave abajo en el 14% exterior, y sombra del círculo 40 px hacia abajo;
  - el logo original (no se redibuja): blanco sobre el color de la marca si es de un color, con sus colores si
    contrastan, oscuro si el fondo es claro, y con relieve (sombra x=6, y=15, desenfoque 11);
  - tamaño por la forma: isotipo 48% del diámetro, alto 44%, intermedio 58% de ancho, texto 68% de ancho.
Escribe _revisar.csv con los que la regla no resuelve sola (fondo con foto o degradado, poca resolución,
muchos colores) y una hoja de revisión (hoja_XXX.png) por tanda, para revisar tamaño, color y calidad.
Solo necesita Pillow y numpy.
"""
import argparse
import csv
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

LIENZO, RADIO, CX, CY = 1024, 452, 512, 492
DIAMETRO = 2 * RADIO
NEGRO_MARCA = (0x16, 0x16, 0x1B)
BLANCO = (255, 255, 255)


# ------------------------------------------------------------------ color
def lum(c):
    """Luminancia relativa (WCAG) de un color 0-255."""
    def canal(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = c[:3]
    return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)


def contraste(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def saturacion(c):
    mx, mn = max(c[:3]), min(c[:3])
    return 0 if mx == 0 else (mx - mn) / mx


def es_claro(c):
    return lum(c) > 0.55


def tinta_para(fondo):
    """Blanco sobre fondos de marca; oscuro sobre fondos claros (amarillo, blanco)."""
    return BLANCO if contraste(BLANCO, fondo) >= 2.3 else NEGRO_MARCA


# ------------------------------------------------------------------ lectura del original
def abrir(ruta):
    im = Image.open(ruta)
    im.load()
    return im.convert("RGBA")


def _orilla(arr):
    h, w = arr.shape[:2]
    b = max(2, min(h, w) // 100)
    return np.concatenate([arr[:b].reshape(-1, arr.shape[2]), arr[-b:].reshape(-1, arr.shape[2]),
                           arr[:, :b].reshape(-1, arr.shape[2]), arr[:, -b:].reshape(-1, arr.shape[2])])


def _fondo_suave(arr):
    """Fondo estimado: superficie cuadrática por canal (x, y, x², y², xy) ajustada a los pixeles de la orilla."""
    h, w = arr.shape[:2]
    b = max(3, min(h, w) // 40)
    m = np.zeros((h, w), bool)
    m[:b], m[-b:], m[:, :b], m[:, -b:] = True, True, True, True
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx, yy = xx / w - 0.5, yy / h - 0.5
    X = np.stack([np.ones_like(xx), xx, yy, xx * xx, yy * yy, xx * yy], axis=-1)
    # solo la orilla que se parece al fondo (mediana): un logo que toca la orilla no debe torcer el ajuste
    med = np.median(arr[..., :3][m], axis=0)
    cerca = np.linalg.norm(arr[..., :3] - med, axis=2) < 45
    if (cerca & m).sum() > 0.3 * m.sum():
        m = m & cerca
    A = X[m]
    salida = np.empty((h, w, 3), np.float32)
    for c in range(3):
        y = arr[..., c][m]
        coef, *_ = np.linalg.lstsq(A, y, rcond=None)
        # una pasada robusta: fuera los pixeles de orilla que son logo (el logo toca la orilla)
        r = np.abs(A @ coef - y)
        ok = r < max(12.0, np.percentile(r, 80))
        coef, *_ = np.linalg.lstsq(A[ok], y[ok], rcond=None)
        salida[..., c] = X @ coef
    return salida


def _quitar_motas(alpha, minimo=0.0006):
    """Quita islas pequeñas y débiles del alpha (ruido de compresión), conserva todo lo que tenga cuerpo."""
    try:
        from scipy import ndimage
    except ImportError:
        return alpha
    lab, n = ndimage.label(alpha > 0.15)
    if n == 0:
        return alpha
    area = ndimage.sum(np.ones_like(alpha), lab, range(1, n + 1))
    fuerza = ndimage.maximum(alpha, lab, range(1, n + 1))
    quita = np.zeros(n + 1, bool)
    quita[1:] = (area < minimo * alpha.size) & (fuerza < 0.6)
    out = alpha.copy()
    out[quita[lab]] = 0
    return out


def separar(im):
    """(fondo RGB o None si es transparente, alpha del logo 0-1, color uniforme?) a partir del original."""
    arr = np.asarray(im).astype(np.float32)
    rgb, a = arr[..., :3], arr[..., 3] / 255
    orilla = _orilla(arr)
    if (orilla[:, 3] < 40).mean() > 0.8:                      # PNG con fondo transparente
        return None, np.clip((a - 0.05) / 0.9, 0, 1), True
    fondo = np.median(orilla[orilla[:, 3] > 200][:, :3], axis=0)
    dist_orilla = np.linalg.norm(orilla[:, :3] - fondo, axis=1)
    uniforme = (dist_orilla < 28).mean() > 0.88
    # el fondo puede traer degradado, viñeta o un recuadro apenas distinto (JPG de LinkedIn): se modela como una
    # superficie suave ajustada a la orilla, y la distancia se mide contra ese fondo local
    plano_fondo = _fondo_suave(arr)
    dist = np.linalg.norm(rgb - plano_fondo, axis=2)
    resid = np.concatenate([dist[:3].ravel(), dist[-3:].ravel(), dist[:, :3].ravel(), dist[:, -3:].ravel()])
    resid = resid[resid < 30] if (resid < 30).mean() > 0.3 else resid     # lo que es logo tocando la orilla no cuenta
    piso = float(min(max(10.0, np.percentile(resid, 97) + 8), 40.0))
    # cobertura proporcional: la distancia al fondo contra la del color sólido más cercano (máximo local)
    cerca = np.asarray(Image.fromarray(np.clip(dist, 0, 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9))).astype(np.float32)
    alpha = np.clip((dist - piso) / np.maximum(cerca - piso, 30), 0, 1) * a
    # manchas sueltas de ruido (JPG) que no tocan el logo: fuera
    alpha = _quitar_motas(alpha)
    return tuple(int(v) for v in fondo), alpha, uniforme


def colores_del_logo(im, alpha, n=8):
    """[(color, proporción)] de los colores sólidos del logo, del que más cubre al que menos."""
    arr = np.asarray(im)[..., :3]
    px = arr[alpha > 0.85]
    if len(px) < 30:
        return []
    paso = max(1, len(px) // 40000)
    q = Image.fromarray(px[::paso].reshape(1, -1, 3).astype(np.uint8)).quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[: n * 3]
    cuenta = np.bincount(np.asarray(q).ravel(), minlength=n)
    total = cuenta.sum()
    grupos = []
    for i in np.argsort(-cuenta):
        if cuenta[i] == 0:
            continue
        c = tuple(pal[i * 3: i * 3 + 3])
        for g in grupos:                                   # juntar tonos casi iguales (antialias, JPG)
            if np.linalg.norm(np.subtract(g[0], c)) < 40:
                g[1] += cuenta[i] / total
                break
        else:
            grupos.append([c, cuenta[i] / total])
    return [(tuple(g[0]), g[1]) for g in grupos]


def decidir_colores(fondo_original, colores):
    """(color del círculo, regla de recoloreo, nota). Reglas 3 y 4 de la guía."""
    if fondo_original is not None and not (es_claro(fondo_original) and saturacion(fondo_original) < 0.18):
        # El logo ya viene sobre el color de su marca
        fondo = NEGRO_MARCA if lum(fondo_original) < 0.02 and saturacion(fondo_original) < 0.25 else fondo_original
        return fondo, "conservar", "fondo de la marca"
    if not colores:
        return NEGRO_MARCA, "tinta", "sin colores claros"
    vivos = sorted([(c, p) for c, p in colores if saturacion(c) > 0.25 and 0.01 < lum(c) < 0.9], key=lambda x: -x[1])
    if not vivos:                                          # logo negro o gris sobre blanco
        return NEGRO_MARCA, "tinta", "logo negro"
    principal, part = vivos[0]
    tonos = _tonos_distintos([c for c, p in vivos if p > 0.08])
    multicolor = (len([p for c, p in vivos if p > 0.12]) >= 3 and part < 0.5) or (tonos >= 3 and part < 0.6)
    if multicolor:
        return (250, 250, 250), "conservar", "multicolor: fondo blanco"
    return principal, ("principal_a_tinta", principal), "color principal de la marca"


def _tonos_distintos(colores):
    """Cuántos tonos claramente distintos (más de 40° en el círculo cromático) hay entre los colores vivos."""
    import colorsys
    hs = []
    for c in colores:
        h = colorsys.rgb_to_hsv(*(v / 255 for v in c))[0] * 360
        if all(min(abs(h - x), 360 - abs(h - x)) > 60 for x in hs):
            hs.append(h)
    return len(hs)


def _contraste_px(arr, fondo):
    c = arr / 255
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    l = 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]
    lf = lum(fondo)
    return (np.maximum(l, lf) + 0.05) / (np.minimum(l, lf) + 0.05)


def _a_orillas(cambia, alpha):
    """La decisión se toma en lo sólido del logo y se extiende a sus orillas suaves (si no, salen contornos)."""
    solido = alpha > 0.85
    decide = Image.fromarray(((cambia & solido) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7))
    conserva = Image.fromarray(((~cambia & solido) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7))
    d, c = np.asarray(decide) > 0, np.asarray(conserva) > 0
    return (cambia & solido) | (~solido & d & ~(c & ~d)) | (~solido & d & c & cambia)


def recolorear(im, alpha, fondo, regla, fondo_original=None):
    """RGBA del logo ya recoloreado para ir sobre el círculo."""
    arr = np.asarray(im).astype(np.float32)[..., :3]
    if fondo_original is not None:
        # quitar el fondo viejo de las orillas suaves: si no, quedan halos o contornos al cambiar de fondo
        a = np.maximum(alpha, 0.25)[..., None]
        arr = ((arr - (1 - a) * np.array(fondo_original, np.float32)) / a).clip(0, 255)
    tinta = np.array(tinta_para(fondo), np.float32)
    if regla == "tinta":
        rgb = np.broadcast_to(tinta, arr.shape).copy()
    elif regla == "conservar":
        rgb = arr.copy()
        rgb[_a_orillas(_contraste_px(arr, fondo) < 2.3, alpha)] = tinta   # cada color que no contrasta, a la tinta
    else:
        _, principal = regla
        rgb = arr.copy()
        cerca = np.linalg.norm(arr - np.array(principal, np.float32), axis=2) < 70
        # el resto de los colores se conserva si contrasta (2.3:1); si no, también va en la tinta
        cambia = cerca | (_contraste_px(arr, fondo) < 2.3)
        rgb[_a_orillas(cambia, alpha)] = tinta
    out = np.dstack([rgb, alpha * 255]).clip(0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


# ------------------------------------------------------------------ tamaño y posición
def recortar(logo):
    a = np.asarray(logo)[..., 3]
    ys, xs = np.where(a > 20)
    if len(xs) == 0:
        return None
    return logo.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))


def medida(w, h):
    """(lado que manda, % del diámetro, tipo). Regla 5 de la guía."""
    r = w / h
    if r < 0.75:
        return "alto", 0.44, "alto"
    if r <= 1.6:
        return "mayor", 0.48, "isotipo"
    if r <= 3.0:
        return "ancho", 0.58, "intermedio"
    return "ancho", 0.68 if r < 6 else 0.70, "texto"


def escalar(logo):
    w, h = logo.size
    lado, pct, tipo = medida(w, h)
    objetivo = pct * DIAMETRO
    f = objetivo / (h if lado == "alto" else w if lado == "ancho" else max(w, h))
    # ninguna esquina pasa del 80% del radio
    esquina = ((w * f / 2) ** 2 + (h * f / 2) ** 2) ** 0.5
    if esquina > 0.8 * RADIO * 1.15:                       # la caja, no el dibujo: un poco de holgura
        f *= 0.8 * RADIO * 1.15 / esquina
    nuevo = (max(1, round(w * f)), max(1, round(h * f)))
    return logo.resize(nuevo, Image.LANCZOS), tipo, f


def centro_optico(logo):
    """Corrimiento hacia el centro de peso visual (la mitad de la diferencia con el centro de la caja)."""
    a = np.asarray(logo)[..., 3].astype(np.float32)
    if a.sum() == 0:
        return 0, 0
    ys, xs = np.indices(a.shape)
    cx, cy = (xs * a).sum() / a.sum(), (ys * a).sum() / a.sum()
    return round((logo.width / 2 - cx) * 0.5), round((logo.height / 2 - cy) * 0.5)


# ------------------------------------------------------------------ estilo 3D mate
def circulo(fondo):
    claro = es_claro(fondo)
    ys, xs = np.mgrid[0:LIENZO, 0:LIENZO].astype(np.float32)
    dx, dy = xs - CX, ys - CY
    d = np.sqrt(dx * dx + dy * dy)
    borde = np.clip(RADIO + 0.5 - d, 0, 1)                 # orilla suave, sin dientes
    diag = np.clip((dx + dy) / (2 * RADIO * 0.7071), -1, 1)
    u = (diag + 1) / 2
    luz = (1.0 - 0.04 * u) if claro else (1.06 - 0.22 * u)  # de ~110% arriba a la izquierda a ~85% abajo
    rgb = np.array(fondo, np.float32)[None, None, :] * luz[..., None]
    # brillo arriba y sombra abajo, solo en el 14% exterior
    aro = np.clip((d / RADIO - 0.86) / 0.14, 0, 1) ** 1.5
    arriba = np.clip(-dy / RADIO, 0, 1)
    abajo = np.clip(dy / RADIO, 0, 1)
    brillo = aro * arriba * (0.12 if claro else 0.34)
    sombra = aro * abajo * (0.10 if claro else 0.22)
    rgb = rgb * (1 - brillo[..., None]) + 255 * brillo[..., None]
    rgb = rgb * (1 - sombra[..., None])
    out = np.dstack([rgb.clip(0, 255), borde * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def componer(logo, fondo):
    claro = es_claro(fondo)
    base = Image.new("RGBA", (LIENZO, LIENZO), (0, 0, 0, 0))
    disco = circulo(fondo)
    # sombra del círculo: 40 px hacia abajo, desenfoque 36, del tono oscuro de la marca
    oscuro = tuple(int(v * 0.35) for v in fondo) if not claro else (40, 44, 70)
    a = disco.getchannel("A").filter(ImageFilter.GaussianBlur(18)).point(lambda v: int(v * (0.20 if claro else 0.28)))
    sombra = Image.new("RGBA", (LIENZO, LIENZO), (*oscuro, 255))
    sombra.putalpha(a)
    base.alpha_composite(sombra, (0, 40))
    base.alpha_composite(disco)
    # logo con relieve
    ox, oy = centro_optico(logo)
    x = CX - logo.width // 2 + ox
    y = CY - logo.height // 2 + oy
    capa = Image.new("RGBA", (LIENZO, LIENZO), (0, 0, 0, 0))
    capa.alpha_composite(logo, (x, y))
    ra = capa.getchannel("A").filter(ImageFilter.GaussianBlur(5.5)).point(lambda v: int(v * (0.11 if claro else 0.28)))
    relieve = Image.new("RGBA", (LIENZO, LIENZO), (*tuple(int(v * 0.3) for v in fondo), 255))
    relieve.putalpha(ra)
    base.alpha_composite(relieve, (6, 15))
    base.alpha_composite(capa)
    return base


# ------------------------------------------------------------------ uno y muchos
def procesar(ruta, salida):
    im = abrir(ruta)
    # trabajar a ~3x del original: el contorno se calcula sobre la imagen ampliada y queda liso
    escala = max(1, min(4, round(1100 / max(im.size))))
    if escala > 1:
        im = im.resize((im.width * escala, im.height * escala), Image.BILINEAR)   # sin rebote oscuro en las orillas
    fondo_original, alpha, uniforme = separar(im)
    notas = []
    if not uniforme:
        notas.append("fondo con foto o degradado")
    colores = colores_del_logo(im, alpha)
    fondo, regla, porque = decidir_colores(fondo_original, colores)
    logo = recortar(recolorear(im, alpha, fondo, regla, fondo_original))
    if logo is None:
        return {"archivo": os.path.basename(ruta), "estado": "sin logo", "notas": "no se encontró el dibujo"}
    ocupa = (logo.width * logo.height) / (im.width * im.height)
    if ocupa > 0.85:
        notas.append("el logo llena todo el cuadro (¿trae su propio fondo?)")
    lado_original = max(logo.size) / escala
    if lado_original < 110:
        notas.append(f"poca resolución ({round(lado_original)} px)")
    if len([c for c, p in colores if p > 0.08]) >= 5:
        notas.append("muchos colores")
    logo, tipo, f = escalar(logo)
    if f / escala > 3.5:
        notas.append("se amplió mucho")
    final = componer(logo, fondo)
    final.save(salida, optimize=False)
    return {"archivo": os.path.basename(ruta), "estado": "revisar" if notas else "ok", "tipo": tipo,
            "fondo": "#%02X%02X%02X" % tuple(fondo[:3]), "regla": porque, "notas": "; ".join(notas)}


def hoja(rutas, nombres, destino, columnas=10, celda=180):
    filas = (len(rutas) + columnas - 1) // columnas
    h = Image.new("RGB", (columnas * celda, filas * (celda + 26)), (244, 244, 244))
    d = ImageDraw.Draw(h)
    fuente = None
    for f in ("DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial Unicode.ttf",
              "/System/Library/Fonts/Helvetica.ttc"):
        try:
            fuente = ImageFont.truetype(f, 12)
            break
        except OSError:
            continue
    fuente = fuente or ImageFont.load_default()
    for i, (r, n) in enumerate(zip(rutas, nombres)):
        im = Image.open(r).convert("RGBA").resize((celda - 10, celda - 10), Image.LANCZOS)
        x, y = (i % columnas) * celda, (i // columnas) * (celda + 26)
        h.paste(im, (x + 5, y + 5), im)
        d.text((x + celda / 2, y + celda + 4), n[:26], fill=(45, 53, 144), font=fuente, anchor="mt")
    h.save(destino)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("entrada")
    p.add_argument("salida")
    p.add_argument("--tanda", type=int, default=100)
    a = p.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    nombres = {}
    lista = os.path.join(a.entrada, "_nombres.csv")
    if os.path.exists(lista):
        nombres = {r["dominio"]: r["nombre"] for r in csv.DictReader(open(lista, encoding="utf-8"))}
    archivos = sorted(f for f in os.listdir(a.entrada) if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")))
    resultados = []
    for t in range(0, len(archivos), a.tanda):
        hechos, etiquetas = [], []
        for f in archivos[t:t + a.tanda]:
            base = os.path.splitext(f)[0]
            destino = os.path.join(a.salida, base + ".png")
            try:
                r = procesar(os.path.join(a.entrada, f), destino)
            except Exception as e:                       # un archivo raro no detiene la tanda
                r = {"archivo": f, "estado": "error", "notas": f"{type(e).__name__}: {e}"}
            resultados.append(r)
            if os.path.exists(destino) and r["estado"] != "error":
                hechos.append(destino)
                etiquetas.append(("⚠ " if r["estado"] == "revisar" else "") + nombres.get(base, base))
        if hechos:
            hoja(hechos, etiquetas, os.path.join(a.salida, f"hoja_{t // a.tanda + 1:03d}.png"))
        print(f"  tanda {t // a.tanda + 1}: {len(hechos)} logos", flush=True)
    with open(os.path.join(a.salida, "_revisar.csv"), "w", newline="", encoding="utf-8") as s:
        w = csv.DictWriter(s, fieldnames=["archivo", "estado", "tipo", "fondo", "regla", "notas"])
        w.writeheader()
        w.writerows(resultados)
    n_rev = sum(r["estado"] != "ok" for r in resultados)
    print(f"Listo: {len(resultados)} logos, {n_rev} para revisar (ver _revisar.csv y las hojas).")


if __name__ == "__main__":
    main()
