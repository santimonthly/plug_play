"""Hace logos_mty.html con los logos que ya llegaron de LinkedIn (de empresas_mty.csv), para verlos en el navegador.
    python scripts/ver_logos.py            → las primeras 600 leídas, de las más grandes a las más chicas
    python scripts/ver_logos.py --todas
Los links de logo de LinkedIn caducan en unas semanas; al guardar en Supabase se copian a tu bucket."""
import csv, html, os, sys
aqui = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
filas = [f for f in csv.DictReader(open(os.path.join(aqui, "empresas_mty.csv"), encoding="utf-8")) if f.get("li_estado") == "ok"]
sin_logo = [f for f in filas if not f.get("li_logo")]
con_logo = [f for f in filas if f.get("li_logo")]
muestra = con_logo if "--todas" in sys.argv else con_logo[:600]
tarjetas = "\n".join(
    f'<a class="t" href="{html.escape(f["linkedin_url"])}" target="_blank" title="{html.escape(f["li_industria"])}">'
    f'<img loading="lazy" src="{html.escape(f["li_logo"])}" alt="">'
    f'<b>{html.escape(f["li_nombre"] or f["nombre"])}</b><span>{html.escape(f["li_empleados"])} · {html.escape(f["dominio"])}</span></a>'
    for f in muestra)
pagina = f"""<!doctype html><meta charset="utf-8"><title>Logos Monterrey</title>
<style>body{{font-family:-apple-system,Arial,sans-serif;margin:32px;background:#fff;color:#121A3D}}
h1{{font-size:22px}} p{{color:#4A5270}} .g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:14px}}
.t{{display:flex;flex-direction:column;align-items:center;text-align:center;gap:6px;padding:14px;border:1px solid #DCE0F2;border-radius:12px;text-decoration:none;color:inherit}}
.t img{{width:72px;height:72px;object-fit:contain;border-radius:50%;background:#F4F6FF}} b{{font-size:13px}} span{{font-size:11px;color:#4A5270}}</style>
<h1>Logos de LinkedIn · Monterrey</h1>
<p>{len(filas):,} empresas leídas · {len(con_logo):,} con logo · {len(sin_logo):,} sin logo · mostrando {len(muestra):,}</p>
<div class="g">{tarjetas}</div>"""
salida = os.path.join(aqui, "logos_mty.html")
open(salida, "w", encoding="utf-8").write(pagina)
print(f"{len(con_logo):,} con logo de {len(filas):,} leídas → {salida}")
