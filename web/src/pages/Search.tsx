import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type Company } from '../api'
import TrendCard from '../components/TrendCard'
import Logo from '../components/Logo'
import Sankey, { type SLink, type SNode } from '../components/Sankey'

/* ------------------------------------------------ datos de ejemplo (ficticios) */
const DEMO_MONTHS = ['2026-03', '2026-04', '2026-05', '2026-06', '2026-07', '2026-08', '2026-09', '2026-10']
const DEMO = {
  ingreso: [8.4, 9.1, 9.8, 9.5, 10.6, 11.2, 10.9, 12.1],
  ebitda: [0.9, 1.1, 1.4, 1.0, 1.6, 1.8, 1.5, 2.0],
  neta: [0.4, 0.6, 0.8, -0.2, 0.9, 1.1, 0.8, 1.3],
}
const serie = (xs: number[]) => xs.map((v, i) => ({ month: DEMO_MONTHS[i], value: v * 1e6 }))
const C = { ingreso: '#5366ff', costo: '#ff5a65', gasto: '#fdb833', util: '#10e8a0', otras: '#7a7f9e' }
const DEMO_NODES: SNode[] = [
  { id: 'a', label: 'Ventas mostrador', col: 0, value: 7.3e6, color: C.ingreso },
  { id: 'b', label: 'Ventas en línea', col: 0, value: 4.8e6, color: C.ingreso },
  { id: 'ing', label: 'Ingresos', col: 1, value: 12.1e6, color: C.ingreso },
  { id: 'ub', label: 'Utilidad Bruta', col: 2, value: 4.6e6, color: C.util },
  { id: 'cos', label: 'Costos', col: 2, value: 7.5e6, color: C.costo },
  { id: 'eb', label: 'EBITDA', col: 3, value: 2.0e6, color: C.util },
  { id: 'gas', label: 'Gastos', col: 3, value: 2.6e6, color: C.gasto },
  { id: 'mp', label: 'Materias primas', col: 3, value: 5.6e6, color: C.costo },
  { id: 'mo', label: 'Mano de obra', col: 3, value: 1.9e6, color: C.costo },
  { id: 'un', label: 'Utilidad Neta', col: 4, value: 1.3e6, color: C.util },
  { id: 'otr', label: 'Otras cuentas', col: 4, value: 0.7e6, color: C.otras },
  { id: 'nom', label: 'Nómina', col: 4, value: 1.5e6, color: C.gasto },
  { id: 'srv', label: 'Servicios', col: 4, value: 1.1e6, color: C.gasto },
]
const DEMO_LINKS: SLink[] = [
  { source: 'a', target: 'ing', value: 7.3e6 }, { source: 'b', target: 'ing', value: 4.8e6 },
  { source: 'ing', target: 'ub', value: 4.6e6 }, { source: 'ing', target: 'cos', value: 7.5e6 },
  { source: 'ub', target: 'eb', value: 2.0e6 }, { source: 'ub', target: 'gas', value: 2.6e6 },
  { source: 'cos', target: 'mp', value: 5.6e6 }, { source: 'cos', target: 'mo', value: 1.9e6 },
  { source: 'eb', target: 'un', value: 1.3e6 }, { source: 'eb', target: 'otr', value: 0.7e6 },
  { source: 'gas', target: 'nom', value: 1.5e6 }, { source: 'gas', target: 'srv', value: 1.1e6 },
]

const BENEFITS = [
  { icon: '✦', title: 'AI CFO', text: 'Cada mes te explicamos qué pasó en tus números: qué subió, qué bajó y por qué, en lenguaje de director.' },
  { icon: '↘', title: 'Ahorros potenciales', text: 'Detectamos costos y gastos que crecen más rápido que tus ingresos, y días de cobro o pago que te están costando caja.' },
  { icon: '⏱', title: 'Tu modelo en minutos', text: 'De tus libros contables a estado de resultados, balance y flujo, sin capturar nada en Excel.' },
  { icon: '◎', title: 'Más de 40 indicadores', text: 'Márgenes, ciclo de conversión, liquidez, deuda neta / EBITDA, ROE y más, mes a mes y últimos 12 meses.' },
  { icon: '✓', title: 'Números que cuadran', text: 'Validamos tu balanza antes de calcular. Si algo no cuadra, te decimos exactamente dónde.' },
  { icon: '🔒', title: 'Privado por diseño', text: 'Tu perfil público solo muestra datos públicos. Tus libros y tu modelo los ven tú y tu equipo.' },
]

export default function Search() {
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const [items, setItems] = useState<Company[]>([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [loading, setLoading] = useState(false)
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (q.trim().length < 2) { setItems([]); return }
    setLoading(true)
    const t = setTimeout(() => {
      api.companies(q.trim()).then((r) => { setItems(r.items.slice(0, 8)); setActive(0) }).catch(() => setItems([])).finally(() => setLoading(false))
    }, 120)
    return () => clearTimeout(t)
  }, [q])

  useEffect(() => {
    const close = (e: MouseEvent) => { if (!boxRef.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  const pick = (c: Company) => nav(`/empresa/${c.slug}`)
  const onKey = (e: React.KeyboardEvent) => {
    if (!items.length) return
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => Math.min(items.length - 1, a + 1)) }
    if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(0, a - 1)) }
    if (e.key === 'Enter') { e.preventDefault(); pick(items[active]) }
    if (e.key === 'Escape') setOpen(false)
  }
  const showList = open && q.trim().length >= 2

  return (
    <div>
      <section className="bg-hero text-white -mt-[76px] pt-[76px]">
        <div className="mx-auto max-w-4xl px-6 pt-16 pb-40 text-center">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/40 px-5 py-1.5 text-[15px]">
            <span aria-hidden>✦</span> Tu modelo financiero en minutos <span aria-hidden>→</span>
          </span>
          <h1 className="mt-8 text-5xl sm:text-6xl font-semibold tracking-tight leading-[1.02]">
            Encuentra tu empresa.<br />Tus finanzas con <em className="text-gradient-light font-normal pr-1">superpoderes</em>
          </h1>
          <p className="mt-6 text-white/85 text-xl">
            Reclama tu perfil, sube tus libros contables y obtén estado de resultados, balance, flujo e indicadores.
          </p>

          {/* Buscador tipo combobox: escribes, eliges de la lista */}
          <div ref={boxRef} className="relative mx-auto mt-10 max-w-xl text-left">
            <div className="flex items-center gap-2 rounded-2xl bg-white p-1.5 pl-5 shadow-[0_18px_40px_-18px_rgb(16_20_58/0.55)] ring-2 ring-white/60">
              <input
                className="flex-1 bg-transparent py-3 text-[17px] text-ink outline-none placeholder:text-ink-2/70"
                placeholder="Escribe el nombre de tu empresa…"
                value={q}
                role="combobox"
                aria-expanded={showList}
                aria-controls="sugerencias"
                onFocus={() => setOpen(true)}
                onChange={(e) => { setQ(e.target.value); setOpen(true) }}
                onKeyDown={onKey}
              />
              <button
                aria-label="Buscar"
                className="grid h-11 w-11 place-items-center rounded-xl bg-brand-gradient text-white text-lg disabled:opacity-40"
                disabled={!items.length}
                onClick={() => items[active] && pick(items[active])}
              >→</button>
            </div>
            {showList && (
              <ul id="sugerencias" role="listbox" className="absolute z-10 mt-2 w-[min(42rem,92vw)] left-1/2 -translate-x-1/2 overflow-hidden rounded-2xl bg-white py-1.5 shadow-[0_20px_44px_-18px_rgb(16_20_58/0.5)] ring-1 ring-line">
                {items.map((c, i) => (
                  <li
                    key={c.slug}
                    role="option"
                    aria-selected={i === active}
                    onMouseEnter={() => setActive(i)}
                    onMouseDown={(e) => { e.preventDefault(); pick(c) }}
                    className={`mx-1.5 flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 ${i === active ? 'bg-[#eef0fb]' : ''}`}
                  >
                    <Logo name={c.name} logoUrl={c.logo_url} domain={c.logo_domain} website={c.website} emoji={c.emoji} size={26} />
                    <span className="font-semibold text-ink whitespace-nowrap max-w-[55%] truncate">{c.grouped ? c.brand_name : c.name}</span>
                    {c.grouped
                      ? <span className="shrink-0 rounded-full bg-[#eef0fb] px-2 py-0.5 text-xs text-brand">{c.units} unidades</span>
                      : <span className="truncate text-ink-2">{c.description || `${c.emoji ? `${c.emoji} ` : ''}${c.industry || c.activity}`}</span>}
                    <span className="ml-auto shrink-0 font-mono text-xs text-ink-2">{c.logo_domain || (c.website ? c.website.replace(/^(https?:\/\/)?(www\.)?/, '') : (c.city || c.state))}</span>
                  </li>
                ))}
                {loading && items.length === 0 && <li className="px-5 py-3 text-sm text-ink-2">Buscando…</li>}
                {!loading && items.length === 0 && (
                  <li className="px-5 py-3 text-sm text-ink-2">No encontramos «{q}». Revisa el nombre o prueba con la razón social.</li>
                )}
              </ul>
            )}
          </div>
        </div>
      </section>

      {/* ---------------------------------------------- así se ve tu plataforma */}
      <section className="mx-auto max-w-6xl px-6 -mt-16">
        <div className="text-center">
          <h2 className="text-4xl font-semibold tracking-tight text-gradient pb-1">Así se verán tus finanzas</h2>
          <p className="text-ink-2 mt-1 text-lg">Esto es lo que recibes al subir tus libros. <span className="text-xs uppercase tracking-[0.14em] text-brand font-semibold ml-1">Datos de ejemplo</span></p>
        </div>
        <div className="mt-8 grid gap-4 md:grid-cols-3">
          <TrendCard label="Ingreso" color={C.ingreso} series={serie(DEMO.ingreso)} yoyBase={9.6e6} />
          <TrendCard label="EBITDA" color={C.util} series={serie(DEMO.ebitda)} yoyBase={1.5e6} />
          <TrendCard label="Utilidad Neta" color={C.util} series={serie(DEMO.neta)} yoyBase={0.9e6} />
        </div>
        <div className="card bg-soft p-6 mt-4">
          <div className="flex items-baseline justify-between gap-4">
            <h3 className="text-xl"><span className="font-semibold" style={{ color: '#1c2266' }}>Estado de resultados</span> <span className="text-ink-2">| Flujo del mes</span></h3>
            <span className="text-xs text-ink-2">Millones (M) · % sobre ingresos</span>
          </div>
          <Sankey nodes={DEMO_NODES} links={DEMO_LINKS} base={12.1e6} height={420} />
        </div>
      </section>

      {/* ------------------------------------------------------------ beneficios */}
      <section className="mx-auto max-w-6xl px-6 py-20">
        <div className="text-center">
          <h2 className="text-4xl font-semibold tracking-tight text-gradient pb-1">Tu AI CFO, listo hoy</h2>
          <p className="text-ink-2 mt-1 text-lg">Lo que gana tu empresa con Monthly</p>
        </div>
        <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {BENEFITS.map((b) => (
            <div key={b.title} className="card p-6">
              <span className="grid h-11 w-11 place-items-center rounded-2xl bg-brand-gradient text-white text-lg" aria-hidden>{b.icon}</span>
              <h3 className="mt-4 text-lg font-semibold" style={{ color: '#1c2266' }}>{b.title}</h3>
              <p className="mt-1.5 text-ink-2">{b.text}</p>
            </div>
          ))}
        </div>
        <div className="mt-12 text-center">
          <button className="btn-primary !px-8 !py-3" onClick={() => { window.scrollTo({ top: 0, behavior: 'smooth' }); setTimeout(() => document.querySelector<HTMLInputElement>('input[role=combobox]')?.focus(), 400) }}>
            Busca tu empresa →
          </button>
        </div>
      </section>
    </div>
  )
}
