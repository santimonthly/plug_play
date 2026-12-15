# Monthly plug & play — MVP

Una empresa encuentra su perfil, lo reclama, sube sus libros contables y obtiene su
modelo financiero Monthly (estado de resultados, balance, flujo e indicadores) después de pagar.

```
Perfil → Reclamar → Subir libros → Balanza y validación → Mapeo → Adelanto → Pago → Plataforma
```

## Correr en local

Requisitos: Python 3.11+ y Node 20+.

```bash
# 1. Motor (API) — terminal 1
cd engine
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 2. Web — terminal 2
cd web
npm install
npm run dev        # http://localhost:5173
```

Para probar: busca "Come Verde", reclama el perfil y sube el libro mayor de Odoo.
Si subes solo 2026, el balance arranca en cero: sube también la historia (ver abajo)
o una balanza de saldos iniciales.

## Cómo está armado

| Paso | Dónde | IA |
|---|---|---|
| Leer libro mayor de Odoo (CSV/XLSX) | `engine/app/ledger.py` | No |
| Balanza mensual + validaciones de cuadre | `engine/app/trial_balance.py` | No |
| Mapeo de cuentas al Input | `engine/app/mapping.py` | Opcional (agente) |
| Modelo: ER, balance, flujo, KPIs | `engine/app/model.py` | No |
| Exportar el Input para el Excel | `engine/app/export.py` | No |
| API | `engine/app/main.py` | — |
| Web | `web/src/` | — |

**Regla:** la IA interpreta y mapea; las sumas y los cálculos son código.

### Mapeo

Para cada cuenta, en orden:
1. **Memoria**: mapeos que ya hicieron los financieros (`engine/seed/mapping_library.json`,
   sacado del Input de Come Verde) + lo que confirman los clientes (`storage/library_learned.json`).
2. **Reglas del código agrupador SAT** (Odoo México lo usa).
3. **Parecido de nombre** contra la memoria.
4. **Agente** (si `MONTHLY_AGENT_URL` está configurado) para lo dudoso. Contrato en
   [`docs/contrato-agente.md`](docs/contrato-agente.md).

Debajo de 80% de confianza, la cuenta va a la cola de confirmación del cliente.

Prueba con Come Verde, **solo con reglas** (sin memoria): 237 de 243 cuentas iguales a
como las mapearon los financieros; 39 van a revisión; 2 se van con confianza alta pero
distinto (factoraje y comisiones bancarias → el motor dice "Gasto financiero", los
financieros pusieron "Otros Ingresos/Gastos").

### Verificación contra el Excel

`engine/tests/test_comeverde.py` compara el motor contra la hoja **Cálculos** de
Come Verde a oct-26: resumen del ER, balance, flujo (operación, inversión,
financiamiento, libre) y KPIs (LTM, días clientes/inventario/proveedores, ciclo de
conversión, liquidez, deuda neta/EBITDA, cobertura, ROE, ROA, NOPAT, runway).
Todo coincide.

Los archivos del cliente **no** van en el repo. Para correr la prueba:

```bash
cd engine
python scripts/consolidado_a_mayor.py <Consolidado.csv> <carpeta>/historico_2024_2025.csv
cp <Libro_Mayor_2026.csv> <carpeta>/Grupo_Comeverde-Archivo_de_Trabajo_Oct26Libro_Mayor_Ene-Oct_2026.csv
MONTHLY_FIXTURES=<carpeta> pytest
```

Notas que salieron al replicar el Excel:
- **FCF LTM**: mes a mes el Excel calcula flujo libre = operación − capex, pero el
  "FCF LTM" suma el flujo de efectivo total. El motor usa operación − capex en ambos.
- **Días inventario** se calcula contra ingreso promedio (no contra costo), igual que el Excel.
- La línea revolvente de Santander (202.01.02) está mapeada a "Cuentas por Pagar",
  no a deuda; por eso Deuda neta / EBITDA sale negativa.

## Directorio de empresas (Supabase)

El buscador consulta las ~198 mil empresas del DENUE en el proyecto de Supabase
**monthly-Base**, por medio de dos funciones de solo lectura:

- `directorio_buscar(q, lim)`: primero las empresas cuyo nombre empieza con el texto
  (índice de prefijo) y después las que lo contienen (trigramas). Ordena primero las que tienen sitio web y luego por tamaño.
- `directorio_empresa(empresa_id)`: el perfil público de una empresa.

Solo exponen columnas públicas (nombre, razón social, actividad, industria, sector,
tamaño, sitio web). Las tablas siguen sin acceso para `anon`.
No tocan `buscar_empresas`, que es la del agente.

Configúralo en `engine/.env` (ver `engine/.env.example`):

```
SUPABASE_URL=https://qvmvqvgubwnngivxusqg.supabase.co
SUPABASE_ANON_KEY=sb_publishable_...
```

Sin `.env`, el buscador usa los perfiles demo de `engine/seed/companies.json`.
El logo sale del sitio web de cada empresa (favicon). Si no tiene sitio, se muestra su inicial.

## Lo que falta para producción

- Supabase: auth, storage privado para libros y tablas (`supabase/migrations/0001_init.sql`).
- Pago real (Stripe / Mercado Pago) en `POST /checkout`.
- Verificación del reclamo (correo con dominio de la empresa o revisión manual).
- Más formatos de libros (CONTPAQi, Aspel, XML del SAT).
- Benchmarks anónimos por giro en el perfil público.
- Correos de "reclama tu perfil" desde un dominio aparte de monthly.la.

### Logos

Cada empresa toma su logo en este orden:
1. **Logo scrapeado** de su sitio (Supabase Storage, bucket `logos`; columna `directorio_marcas.logo_url`).
2. **Favicon** de su dominio, propio o **heredado de su marca** (p. ej. "Cemex Agregados" usa cemexmexico.com).
3. **Emoji de su industria**.
4. Su inicial.

Herencia por marca: `select * from directorio_recalcular_marcas();` (en Supabase).
Una palabra cuenta como marca solo si **es** el dominio (cemex → cemex.com / cemexmexico.com), la mayoría
de las empresas con esa palabra y sitio usan ese dominio, y hay al menos 2 establecimientos con sitio propio.
El buscador agrupa las unidades de una marca en una sola fila ("Cemex · 12 unidades").

Scraper de logos (reanudable, respeta robots.txt):

```bash
cd engine && source .venv/bin/activate
pip install -r scripts/requirements-scraper.txt
export SUPABASE_URL=https://qvmvqvgubwnngivxusqg.supabase.co
export SUPABASE_SERVICE_ROLE_KEY=...   # Supabase → Settings → API keys. Nunca al repo.
python scripts/scrape_logos.py --limit 200     # prueba
python scripts/scrape_logos.py --concurrency 25
```

### Descripciones ("a qué se dedica")

`engine/scripts/describe_companies.py` lee el sitio de cada empresa (inicio + "Nosotros") y un modelo de
Claude escribe 1-2 oraciones usando **solo** ese texto. Si no queda claro, guarda `sin_info` y el perfil
muestra la actividad registrada en el DENUE. Necesita `ANTHROPIC_API_KEY` además de la secret key de Supabase.
Genera `descripciones_muestra.csv` para revisar la calidad.
