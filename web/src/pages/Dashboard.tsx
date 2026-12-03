import { useEffect, useMemo, useState } from 'react'
import { api, type ModelResult } from '../api'
import BarChart from '../components/BarChart'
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
  useEffect(() => { api.model(id).then(setM).catch((e) => setErr(e.message)) }, [id])

  const cols = useMemo(() => (m ? m.months.slice(-n) : []), [m, n])
  if (err) return <p className="text-bad">{err}</p>
  if (!m) return <p className="text-ink-2 text-sm">Cargando…</p>
  const last = m.months[m.months.length - 1]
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

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1">
          {TABS.map((t) => (
            <button key={t} onClick={() => setTab(t)} className={`rounded-full px-4 py-1.5 text-[15px] transition ${tab === t ? 'pill-active font-semibold text-ink' : 'border-2 border-transparent text-ink-2 hover:text-brand'}`}>{t}</button>
          ))}
        </div>
        <div className="flex items-center gap-3">
          {tab !== 'Resumen' && (
            <select className="input w-auto" value={n} onChange={(e) => setN(Number(e.target.value))}>
              <option value={6}>Últimos 6 meses</option><option value={12}>Últimos 12 meses</option><option value={999}>Todo el periodo</option>
            </select>
          )}
          <a className="btn-ghost" href={api.inputUrl(id)}>Descargar input (CSV)</a>
        </div>
      </div>

      <div className="mt-6">
        {tab === 'Resumen' && (
          <div className="space-y-6">
            <p className="text-sm text-ink-2">Cierre de {monthLabel(last)} · {k.meses_ltm} meses en los indicadores de 12 meses</p>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ['Ingreso', `$${money(s['Ingreso'])}`, `LTM $${money(k['Ingreso LTM'])}`],
                ['EBITDA', `$${money(s['EBITDA'])}`, `Margen ${pct(k['EBITDA Margin'])} · LTM ${pct(k['EBITDA Margin LTM'])}`],
                ['Utilidad neta', `$${money(s['Utilidad neta'])}`, `Margen ${pct(k['Net Margin'])}`],
                ['Ciclo de conversión', `${num(k['Ciclo de conversión 12m'], 1)} días`, `Clientes ${num(k['Días clientes 12m'], 0)} · Proveedores ${num(k['Días proveedores 12m'], 0)}`],
                ['Efectivo', `$${money(k['Efectivo'])}`, `Runway ${num(k['Cash Runway (meses)'], 1)} meses`],
                ['Deuda neta / EBITDA', num(k['Deuda neta / EBITDA'], 2), `Cobertura de intereses ${num(k['Cobertura de intereses'], 1)}x`],
                ['Current ratio', num(k['Current Ratio'], 2), `Quick ${num(k['Quick Ratio'], 2)}`],
                ['ROE', pct(k['ROE']), `ROA ${pct(k['ROA'])}`],
              ].map(([a, b, c]) => (
                <div key={a} className="card accent-bar p-4"><div className="text-xs text-ink-2">{a}</div><div className="text-xl font-semibold num mt-1">{b}</div><div className="text-xs text-ink-2 mt-1 num">{c}</div></div>
              ))}
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <BarChart title="Ingreso mensual" data={m.months.slice(-12).map((mo) => ({ month: mo, value: m.summary[mo]['Ingreso'] }))} />
              <BarChart title="EBITDA mensual" data={m.months.slice(-12).map((mo) => ({ month: mo, value: m.summary[mo]['EBITDA'] }))} />
            </div>
          </div>
        )}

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
  )
}
