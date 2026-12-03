import { useEffect, useMemo, useState } from 'react'
import { api, type ModelResult } from '../api'
import TrendCard, { M } from '../components/TrendCard'
import Sankey, { type SLink, type SNode } from '../components/Sankey'
import { money, monthLabel, num, pct } from '../fmt'

const TABS = ['Resumen', 'Estado de resultados', 'Balance', 'Flujo de efectivo', 'Indicadores'] as const

const BS_ROWS: [string, boolean][] = [
  ['Bancos', false], ['Caja Chica', false], ['Inversiones Temporales', false], ['Inventario', false], ['Clientes', false],
  ['Impuestos por Cobrar', false], ['Cuentas por Cobrar', false], ['Pagos Anticipados', false], ['Activo circulante', true],
  ['Activo Fijo', false], ['Activo Intangible', false], ['Otros Activos LP', false], ['Depreciación Acumulada', false],
  ['Amortización Acumulada', false], ['Activo no circulante', true], ['Total activo', true],
  ['Proveedores', false], ['Impuestos por Pagar', false], ['Cobros Anticipados', false], ['Cuentas por Pagar', false],
  ['Deuda Corto Plazo', false], ['Pasivo circulante', true], ['Deuda Largo Plazo', false], ['Otros Pasivos LP', false],
  ['Pasivo no circulante', true], ['Total pasivo', true], ['Capital de Accionistas', false], ['Utilidades Retenidas', false],
  ['Total capital', true], ['Pasivo y capital', true],
]
const CF_TOTALS = new Set(['Flujo de operación', 'Flujo de inversión', 'Flujo de financiamiento', 'Flujo de efectivo', 'Flujo libre de efectivo'])

type Fmt = 'money' | 'pct' | 'days' | 'x'
const KPI_GROUPS: { title: string; rows: [string, Fmt][] }[] = [
  { title: 'Márgenes', rows: [['Gross Margin', 'pct'], ['EBITDA Margin', 'pct'], ['Operating Margin', 'pct'], ['Net Margin', 'pct'], ['Gross Margin LTM', 'pct'], ['EBITDA Margin LTM', 'pct'], ['Net Margin LTM', 'pct'], ['OCF Margin LTM', 'pct']] },
  { title: 'Últimos 12 meses', rows: [['Ingreso LTM', 'money'], ['EBITDA LTM', 'money'], ['Utilidad neta LTM', 'money'], ['NOPAT LTM', 'money'], ['OCF LTM', 'money'], ['FCF LTM', 'money']] },
  { title: 'Ciclo de efectivo', rows: [['Días clientes 12m', 'days'], ['Días inventario 12m', 'days'], ['Días proveedores 12m', 'days'], ['Ciclo de conversión 12m', 'days'], ['Días clientes 3m', 'days'], ['Días proveedores 3m', 'days'], ['Ciclo de conversión 3m', 'days']] },
  { title: 'Liquidez', rows: [['Current Ratio', 'x'], ['Quick Ratio', 'x'], ['Cash Ratio', 'x'], ['Capital de trabajo', 'money'], ['Efectivo', 'money'], ['Cash Runway (meses)', 'x']] },
  { title: 'Solvencia y rentabilidad', rows: [['Deuda total', 'money'], ['Deuda neta', 'money'], ['Deuda neta / EBITDA', 'x'], ['Cobertura de intereses', 'x'], ['Liability Ratio', 'pct'], ['ROE', 'pct'], ['ROA', 'pct'], ['Equity Multiplier', 'x']] },
]
const f = (v: number | null | undefined, t: Fmt) => (t === 'money' ? money(v) : t === 'pct' ? pct(v) : t === 'days' ? num(v, 1) : num(v, 2))

export default function Dashboard({ id }: { id: string }) {
  const [m, setM] = useState<ModelResult | null>(null)
  const [err, setErr] = useState('')
  const [tab, setTab] = useState<(typeof TABS)[number]>('Resumen')
  const [n, setN] = useState(12)
  const [open, setOpen] = useState<Record<string, boolean>>({})
  const [per, setPer] = useState('')
  useEffect(() => { api.model(id).then(setM).catch((e) => setErr(e.message)) }, [id])

  const cols = useMemo(() => (m ? m.months.slice(-n) : []), [m, n])
  if (err) return <p className="text-bad">{err}</p>
  if (!m) return <p className="text-ink-2 text-sm">Cargando…</p>
  const last = per && m.months.includes(per) ? per : m.months[m.months.length - 1]
  const s = m.summary[last], k = m.kpis[last]

  const Table = ({ children }: { children: React.ReactNode }) => (
    <div className="card overflow-x-auto">
      <table className="w-full text-sm num">
        <thead className="text-ink-2 border-b border-line">
          <tr><th className="p-2.5 text-left font-semibold sticky left-0 bg-white min-w-64">Concepto</th>
            {cols.map((c) => <th key={c} className="p-2.5 text-right font-semibold whitespace-nowrap">{monthLabel(c)}</th>)}</tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
  const Row = ({ label, vals, bold, indent = 0, onClick, fmt = 'money' }: { label: React.ReactNode; vals: (c: string) => number | null | undefined; bold?: boolean; indent?: number; onClick?: () => void; fmt?: Fmt }) => (
    <tr className={`border-b border-line last:border-0 ${bold ? 'font-semibold bg-paper/60' : ''} ${onClick ? 'cursor-pointer hover:bg-paper' : ''}`} onClick={onClick}>
      <td className="p-2.5 sticky left-0 bg-inherit" style={{ paddingLeft: 10 + indent * 16 }}>{label}</td>
      {cols.map((c) => <td key={c} className="p-2.5 text-right whitespace-nowrap">{f(vals(c), fmt)}</td>)}
    </tr>
  )

  const meta = SECTION_META[tab]
  return (
    <div className="grid gap-6 md:grid-cols-[96px_1fr]">
      <aside className="card !rounded-[28px] py-5 px-2 h-fit md:sticky md:top-24 flex md:flex-col gap-1 overflow-x-auto">
        {TABS.map((t) => (
          <button key={t} onClick={() => setTab(t)} className="group flex flex-col items-center gap-1 rounded-2xl px-2 py-2 min-w-20">
            <span className={`grid h-9 w-12 place-items-center rounded-xl transition ${tab === t ? 'bg-brand-40/25 text-brand' : 'text-ink-2 group-hover:text-brand'}`}>
              <Icon name={SECTION_META[t].icon} />
            </span>
            <span className={`text-[12px] leading-tight text-center ${tab === t ? 'font-semibold text-ink' : 'text-ink-2'}`}>{SECTION_META[t].short}</span>
          </button>
        ))}
      </aside>

      <div className="min-w-0">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="flex items-center gap-3 text-[32px] font-semibold tracking-tight" style={{ color: '#1c2266' }}>
              <span className="text-brand"><Icon name={meta.icon} size={26} /></span>{meta.title}
            </h2>
            <p className="text-ink-2 mt-1 ml-[38px]">{meta.subtitle} {monthLabel(last)}.</p>
          </div>
          <a className="btn-primary" href={api.inputUrl(id)}>Descargar input</a>
        </div>

        <div className="filterbar mt-6">
          {tab === 'Resumen' ? (
            <label className="flex items-center gap-3 text-sm text-ink" >Periodo <span className="text-ink-2" aria-hidden>ⓘ</span>
              <select className="input !w-48" value={last} onChange={(e) => setPer(e.target.value)}>
                {[...m.months].reverse().map((mo) => <option key={mo} value={mo}>{monthLabel(mo)}</option>)}
              </select>
            </label>
          ) : (
            <label className="flex items-center gap-3 text-sm text-ink">Periodo <span className="text-ink-2" aria-hidden>ⓘ</span>
              <select className="input !w-56" value={n} onChange={(e) => setN(Number(e.target.value))}>
                <option value={6}>Últimos 6 meses</option><option value={12}>Últimos 12 meses</option><option value={999}>Todo el periodo</option>
              </select>
            </label>
          )}
          <span className="hidden sm:block h-7 w-px bg-line" />
          <span className="text-sm text-ink">Comparable <span className="text-ink-2">ⓘ</span></span>
          <span className="rounded-full px-4 py-2 text-sm" style={{ background: '#eef0fb' }}>Año anterior (YoY)</span>
          <span className="hidden sm:block h-7 w-px bg-line" />
          <span className="text-sm text-ink">Unidades</span>
          <span className="rounded-full p-1 flex text-sm" style={{ background: '#eef0fb' }}>
            <span className="px-3 py-1 text-ink-2">K</span><span className="px-3 py-1 rounded-full bg-white shadow-sm font-semibold">M</span><span className="px-3 py-1 text-ink-2">MXN</span>
          </span>
        </div>

      <div className="mt-6">
        {tab === 'Resumen' && <Resumen m={m} last={last} />}

        {tab === 'Estado de resultados' && (
          <Table>
            {m.pl.map((sec) => {
              const sk = ({ Ingreso: 'Ingreso', Costo: 'Costo', Gasto: 'Gasto', Otras: 'Otras cuentas' } as Record<string, string>)[sec.section]
              return [
                <Row key={sec.section} label={sk} bold vals={(c) => m.summary[c][sk]} />,
                ...sec.categories.flatMap((cat) => {
                  const key = `${sec.section}|${cat.category}`
                  return [
                    <Row key={key} indent={1} label={<span>{open[key] ? '▾' : '▸'} {cat.category}</span>} vals={(c) => cat.values[c]} onClick={() => setOpen({ ...open, [key]: !open[key] })} />,
                    ...(open[key] ? cat.concepts.map((cc) => <Row key={key + cc.concept} indent={2} label={<span className="text-ink-2">{cc.concept}</span>} vals={(c) => cc.values[c]} />) : []),
                  ]
                }),
                sec.section === 'Costo' ? <Row key="ub" label="Utilidad bruta" bold vals={(c) => m.summary[c]['Utilidad bruta']} /> : null,
                sec.section === 'Gasto' ? <Row key="eb" label="EBITDA" bold vals={(c) => m.summary[c]['EBITDA']} /> : null,
              ]
            })}
            <Row label="Utilidad neta" bold vals={(c) => m.summary[c]['Utilidad neta']} />
          </Table>
        )}

        {tab === 'Balance' && (
          <Table>
            {BS_ROWS.filter(([r, tot]) => tot || m.months.some((mo) => Math.abs(m.balance[mo][r]) > 0.5)).map(([r, tot]) => (
              <Row key={r} label={r} bold={tot} indent={tot ? 0 : 1} vals={(c) => m.balance[c][r]} />
            ))}
            <Row label="Diferencia (debe ser 0)" vals={(c) => m.balance[c]['Check']} />
          </Table>
        )}

        {tab === 'Flujo de efectivo' && (
          <Table>
            {Object.keys(m.cashflow[last]).filter((r) => r !== 'Check').map((r) => (
              <Row key={r} label={r} bold={CF_TOTALS.has(r)} indent={CF_TOTALS.has(r) ? 0 : 1} vals={(c) => m.cashflow[c][r]} />
            ))}
            <Row label="Diferencia vs. bancos (debe ser 0)" vals={(c) => m.cashflow[c]['Check']} />
          </Table>
        )}

        {tab === 'Indicadores' && (
          <Table>
            {KPI_GROUPS.flatMap((g) => [
              <tr key={g.title}><td colSpan={cols.length + 1} className="p-2.5 pt-4 text-xs uppercase tracking-wide text-ink-2 sticky left-0 bg-white">{g.title}</td></tr>,
              ...g.rows.map(([r, t]) => <Row key={r} label={r} fmt={t} indent={1} vals={(c) => m.kpis[c][r]} />),
            ])}
          </Table>
        )}
      </div>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- resumen */
const C = { ingreso: '#5366ff', costo: '#ff5a65', gasto: '#fdb833', util: '#10e8a0', otras: '#7a7f9e' }
const SECTION_TOTAL: Record<string, string> = { Ingreso: 'Ingreso', Costo: 'Costo', Gasto: 'Gasto', Otras: 'Otras cuentas' }

function Resumen({ m, last }: { m: ModelResult; last: string }) {
  const i = m.months.indexOf(last)
  const win = m.months.slice(Math.max(0, i - 7), i + 1)
  const yoyMonth = i >= 12 ? m.months[i - 12] : null
  const s = m.summary[last], k = m.kpis[last]
  // Costo, gasto y otras cuentas se muestran en positivo, como en la plataforma
  const metrics: { key: string; label: string; color: string; sign: number }[] = [
    { key: 'Ingreso', label: 'Ingreso', color: C.ingreso, sign: 1 },
    { key: 'Costo', label: 'Costo', color: C.costo, sign: -1 },
    { key: 'Gasto', label: 'Gasto', color: C.gasto, sign: -1 },
    { key: 'EBITDA', label: 'EBITDA', color: C.util, sign: 1 },
    { key: 'Otras cuentas', label: 'Otras Cuentas', color: C.otras, sign: -1 },
    { key: 'Utilidad neta', label: 'Utilidad Neta', color: C.util, sign: 1 },
  ]

  // --------- Sankey del mes
  const nodes: SNode[] = [], links: SLink[] = []
  const add = (n: SNode) => { if (n.value > 0.5) nodes.push(n) }
  const link = (a: string, b: string, v: number) => { if (v > 0.5) links.push({ source: a, target: b, value: v }) }
  const sec = (name: string) => m.pl.find((x) => x.section === name)?.categories ?? []
  const ing = Math.max(0, s['Ingreso']), cos = Math.max(0, -s['Costo']), gas = Math.max(0, -s['Gasto'])
  const ub = s['Utilidad bruta'], eb = s['EBITDA'], otr = Math.max(0, -s['Otras cuentas']), un = s['Utilidad neta']
  sec('Ingreso').flatMap((c) => c.concepts).forEach((c, j) => {
    const v = c.values[last]
    if (v > 0) { add({ id: `i${j}`, label: c.concept, col: 0, value: v, color: C.ingreso }); link(`i${j}`, 'ing', v) }
  })
  add({ id: 'ing', label: 'Ingresos', col: 1, value: ing, color: C.ingreso })
  add({ id: 'ub', label: 'Utilidad Bruta', col: 2, value: Math.max(0, ub), color: C.util })
  add({ id: 'cos', label: 'Costos', col: 2, value: cos, color: C.costo })
  link('ing', 'ub', Math.min(Math.max(0, ub), ing)); link('ing', 'cos', Math.min(cos, ing))
  add({ id: 'eb', label: 'EBITDA', col: 3, value: Math.max(0, eb), color: C.util })
  add({ id: 'gas', label: 'Gastos', col: 3, value: gas, color: C.gasto })
  link('ub', 'eb', Math.max(0, eb)); link('ub', 'gas', Math.min(gas, Math.max(0, ub)))
  sec('Costo').forEach((c, j) => { const v = -c.values[last]; if (v > 0) { add({ id: `c${j}`, label: c.category, col: 3, value: v, color: C.costo }); link('cos', `c${j}`, v) } })
  add({ id: 'un', label: 'Utilidad Neta', col: 4, value: Math.max(0, un), color: C.util })
  add({ id: 'otr', label: 'Otras cuentas', col: 4, value: otr, color: C.otras })
  link('eb', 'un', Math.max(0, un)); link('eb', 'otr', Math.min(otr, Math.max(0, eb)))
  sec('Gasto').forEach((c, j) => { const v = -c.values[last]; if (v > 0) { add({ id: `g${j}`, label: c.category, col: 4, value: v, color: C.gasto }); link('gas', `g${j}`, v) } })
  sec('Otras').forEach((c, j) => { const v = -c.values[last]; if (v > 0) { add({ id: `o${j}`, label: c.category, col: 5, value: v, color: C.otras }); link('otr', `o${j}`, v) } })

  return (
    <div className="space-y-8">
      <div className="segbar justify-between">
        {metrics.map((x, j) => (
          <div key={x.key} className={`flex items-center gap-2.5 rounded-full px-4 py-2 ${j === 0 ? 'bg-[#eceef6]' : ''}`}>
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: x.color }} />
            <span className={`text-[15px] ${j === 0 ? 'text-brand font-semibold' : 'text-ink-2'}`}>{x.label}</span>
            <span className="text-[15px] font-semibold num text-ink">{M(x.sign * s[x.key])}<span className="text-xs font-normal text-ink-2"> M</span></span>
          </div>
        ))}
      </div>

      <section>
        <h2 className="text-2xl"><span className="font-semibold" style={{ color: '#1c2266' }}>Resultados</span> <span className="text-ink-2">|</span> <span className="text-ink-2">Tendencia</span></h2>
        <p className="text-xs text-ink-2 mt-0.5">Mes (M) | {monthLabel(last)} | Año anterior (YoY) | MXN | Millones (M)</p>
        <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {metrics.map((x) => (
            <TrendCard key={x.key} label={x.label} color={x.color}
              series={win.map((mo) => ({ month: mo, value: x.sign * m.summary[mo][x.key] }))}
              yoyBase={yoyMonth ? x.sign * m.summary[yoyMonth][x.key] : null} />
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-2xl"><span className="font-semibold" style={{ color: '#1c2266' }}>Estado de resultados</span> <span className="text-ink-2">|</span> <span className="text-ink-2">Flujo</span></h2>
        <p className="text-xs text-ink-2 mt-0.5">Mes (M) | {monthLabel(last)} | MXN | Millones (M) · porcentaje sobre ingresos</p>
        <div className="card bg-soft p-5 mt-4">
          {ing > 0 ? <Sankey nodes={nodes} links={links} base={ing} /> : <p className="text-sm text-ink-2 p-6">Sin ingresos en este mes.</p>}
        </div>
      </section>

      <section>
        <h2 className="text-2xl font-semibold" style={{ color: '#1c2266' }}>Indicadores clave</h2>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            ['Ciclo de conversión', `${num(k['Ciclo de conversión 12m'], 1)} días`, `Clientes ${num(k['Días clientes 12m'], 0)} · Proveedores ${num(k['Días proveedores 12m'], 0)}`],
            ['Efectivo', `$${money(k['Efectivo'])}`, `Runway ${num(k['Cash Runway (meses)'], 1)} meses`],
            ['Deuda neta / EBITDA', num(k['Deuda neta / EBITDA'], 2), `Cobertura de intereses ${num(k['Cobertura de intereses'], 1)}x`],
            ['ROE', pct(k['ROE']), `ROA ${pct(k['ROA'])} · Margen EBITDA LTM ${pct(k['EBITDA Margin LTM'])}`],
          ].map(([a, b, c]) => (
            <div key={a} className="card accent-bar p-4"><div className="text-xs text-ink-2">{a}</div><div className="text-xl font-semibold num mt-1">{b}</div><div className="text-xs text-ink-2 mt-1 num">{c}</div></div>
          ))}
        </div>
      </section>
    </div>
  )
}

const SECTION_META: Record<(typeof TABS)[number], { title: string; short: string; subtitle: string; icon: string }> = {
  'Resumen': { title: 'Resumen', short: 'Resumen', subtitle: 'Ingreso, costos, gastos y utilidad de tu empresa en', icon: 'star' },
  'Estado de resultados': { title: 'Resultados', short: 'Resultados', subtitle: 'Estado de resultados mes a mes, por categoría y concepto, al cierre de', icon: 'bars' },
  'Balance': { title: 'Balance', short: 'Balance', subtitle: 'Activos, pasivos y capital al cierre de', icon: 'scale' },
  'Flujo de efectivo': { title: 'Flujo de efectivo', short: 'Flujo', subtitle: 'Operación, inversión y financiamiento hasta', icon: 'flow' },
  'Indicadores': { title: 'KPIs', short: 'KPIs', subtitle: 'Márgenes, ciclo de efectivo, liquidez y solvencia al cierre de', icon: 'gauge' },
}

function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const p = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const }
  if (name === 'star') return <svg {...p}><path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z" /></svg>
  if (name === 'bars') return <svg {...p}><path d="M6 20V12M12 20V6M18 20v-9" /></svg>
  if (name === 'scale') return <svg {...p}><path d="M12 4v16M5 20h14M5 8h14M5 8l-2.5 6a3 3 0 005 0L5 8zm14 0l-2.5 6a3 3 0 005 0L19 8z" /></svg>
  if (name === 'flow') return <svg {...p}><path d="M3 17l5-6 4 3 6-8M14 6h4v4" /></svg>
  return <svg {...p}><path d="M5 17a8 8 0 1114 0M12 13l3-4" /></svg>
}
