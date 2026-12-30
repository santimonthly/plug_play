import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, type Catalog, type Check, type MappingRow, type Preview, type Workspace as WS } from '../api'
import Checks from '../components/Checks'
import BarChart from '../components/BarChart'
import Dashboard from './Dashboard'
import { money, monthLabel, pct } from '../fmt'

const STEPS = [
  { id: 'subir', label: 'Subir libros' },
  { id: 'validacion', label: 'Validación' },
  { id: 'mapeo', label: 'Mapeo' },
  { id: 'adelanto', label: 'Adelanto' },
  { id: 'plataforma', label: 'Tu plataforma' },
] as const
type StepId = (typeof STEPS)[number]['id']

export default function Workspace() {
  const { id = '' } = useParams()
  const [ws, setWs] = useState<WS | null>(null)
  const [view, setView] = useState<StepId>('subir')
  const [err, setErr] = useState('')

  const load = useCallback(async (jump = true) => {
    try {
      const w = await api.workspace(id)
      setWs(w)
      if (jump) setView(w.step)
    } catch (e) { setErr((e as Error).message) }
  }, [id])
  useEffect(() => { load() }, [load])

  if (err) return <div className="mx-auto max-w-3xl px-6 py-14 text-bad">{err}</div>
  if (!ws) return null
  const reached = STEPS.findIndex((s) => s.id === ws.step)

  return (
    <div className="mx-auto max-w-6xl px-6 py-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="label">{ws.verified ? 'Perfil verificado' : 'Verificación pendiente'}</p>
          <h1 className="text-4xl font-semibold tracking-tight text-gradient pb-1">{ws.company?.name}</h1>
        </div>
        <ol className="flex flex-wrap gap-1 text-sm">
          {STEPS.map((s, i) => {
            const enabled = i <= reached
            const active = s.id === view
            return (
              <li key={s.id}>
                <button
                  disabled={!enabled}
                  onClick={() => setView(s.id)}
                  className={`rounded-full px-4 py-1.5 transition ${active ? 'pill-active font-semibold text-ink' : enabled ? 'border-2 border-transparent text-ink-2 hover:text-brand' : 'border-2 border-transparent text-ink-2/40'}`}
                >
                  <span className="num mr-1 opacity-70">{i + 1}</span>{s.label}
                </button>
              </li>
            )
          })}
        </ol>
      </div>
      <div className="mt-8">
        {view === 'subir' && <Upload ws={ws} onDone={() => load()} onChange={setWs} />}
        {view === 'validacion' && <Validation ws={ws} onNext={() => setView('mapeo')} />}
        {view === 'mapeo' && <Mapping ws={ws} onDone={() => load()} />}
        {view === 'adelanto' && <PreviewView ws={ws} onPaid={() => load()} />}
        {view === 'plataforma' && <Dashboard id={ws.id} />}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ subir */
function Upload({ ws, onDone, onChange }: { ws: WS; onDone: () => void; onChange: (w: WS) => void }) {
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [checks, setChecks] = useState<Check[] | null>(null)
  const mayorRef = useRef<HTMLInputElement>(null)
  const saldosRef = useRef<HTMLInputElement>(null)

  const add = async (files: FileList | null, kind: 'mayor' | 'saldos') => {
    if (!files?.length) return
    setErr(''); setBusy('Subiendo…')
    try { onChange(await api.upload(ws.id, Array.from(files), kind)) } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const process = async () => {
    setErr(''); setBusy('Leyendo tu contabilidad y clasificando tus cuentas…')
    try {
      const r = await api.process(ws.id)
      setChecks(r.checks)
      if (r.ok) {
        // nadie tiene que aprobar el mapeo: si la balanza cuadra, el modelo se arma de una vez
        setBusy('Armando tu modelo…')
        await api.buildModel(ws.id)
      }
      onDone()
    } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }

  return (
    <div className="grid gap-6 md:grid-cols-[1fr_340px]">
      <div className="space-y-4">
        <div className="card p-6">
          <h2 className="font-semibold">1. Tu contabilidad</h2>
          <p className="text-sm text-ink-2 mt-1">
            Súbela como la exporta tu sistema: balanzas de comprobación, libro mayor o auxiliares de CONTPAQi, Aspel COI,
            Odoo o QuickBooks, o tu balance general y estado de resultados por mes. Puedes subir varios archivos y varios
            años; reconocemos el formato y los juntamos.
          </p>
          <input ref={mayorRef} type="file" multiple accept=".csv,.xlsx,.xlsm,.xls" hidden onChange={(e) => add(e.target.files, 'mayor')} />
          <button className="btn-ghost mt-4" onClick={() => mayorRef.current?.click()} disabled={!!busy}>Elegir archivos</button>
        </div>
        <div className="card p-6">
          <h2 className="font-semibold">2. Saldos iniciales <span className="text-ink-2 font-normal">(opcional)</span></h2>
          <p className="text-sm text-ink-2 mt-1">
            Solo si subes un libro mayor de Odoo sin la historia completa: una balanza con Código, Cuenta y Saldo al
            cierre del mes anterior (deudor positivo) para que el balance arranque bien.
          </p>
          <input ref={saldosRef} type="file" accept=".csv,.xlsx" hidden onChange={(e) => add(e.target.files, 'saldos')} />
          <button className="btn-ghost mt-4" onClick={() => saldosRef.current?.click()} disabled={!!busy}>Elegir archivo</button>
        </div>
        {checks && <Checks checks={checks} />}
      </div>
      <aside className="card p-5 h-fit">
        <p className="font-semibold">Archivos</p>
        {ws.files.length === 0 && <p className="text-sm text-ink-2 mt-2">Aún no subes nada.</p>}
        <ul className="mt-3 space-y-2">
          {ws.files.map((f) => (
            <li key={f.name} className="flex items-start justify-between gap-2 text-sm">
              <div className="min-w-0">
                <div className="truncate">{f.name}</div>
                <div className="text-xs text-ink-2">{f.kind === 'mayor' ? 'Contabilidad' : 'Saldos iniciales'} · {(f.size / 1e6).toFixed(1)} MB</div>
              </div>
              <button className="text-xs text-ink-2 hover:text-bad" onClick={async () => onChange(await api.deleteFile(ws.id, f.name))}>Quitar</button>
            </li>
          ))}
        </ul>
        {err && <p className="text-sm text-bad mt-3">{err}</p>}
        <button className="btn-primary w-full mt-5" disabled={!!busy || !ws.files.some((f) => f.kind === 'mayor')} onClick={process}>
          {busy || 'Armar mi modelo'}
        </button>
      </aside>
    </div>
  )
}

/* ------------------------------------------------------------- validación */
function Validation({ ws, onNext }: { ws: WS; onNext: () => void }) {
  const [b, setB] = useState<{ months: string[]; checks: Check[]; ok: boolean } | null>(null)
  useEffect(() => { api.balanza(ws.id).then(setB) }, [ws.id])
  if (!b) return null
  const s = ws.stats
  return (
    <div className="grid gap-6 md:grid-cols-[1fr_300px]">
      <div>
        <h2 className="font-semibold">Balanza de comprobación</h2>
        <p className="text-sm text-ink-2 mt-1">Antes de armar el modelo revisamos que los números cuadren. Esto es aritmética, sin IA.</p>
        {s?.formato && <p className="text-sm text-ink-2 mt-1">{s.formato}</p>}
        <div className="mt-4"><Checks checks={b.checks} /></div>
      </div>
      <aside className="card p-5 h-fit text-sm space-y-2">
        {s?.empresa_en_libros && <div className="flex justify-between"><span className="text-ink-2">Empresa en libros</span><span>{s.empresa_en_libros}</span></div>}
        <div className="flex justify-between"><span className="text-ink-2">Periodo</span><span>{monthLabel(b.months[0])} a {monthLabel(b.months[b.months.length - 1])}</span></div>
        <div className="flex justify-between"><span className="text-ink-2">Cuentas</span><span className="num">{s?.cuentas}</span></div>
        <div className="flex justify-between"><span className="text-ink-2">Movimientos</span><span className="num">{s?.movimientos?.toLocaleString('es-MX')}</span></div>
        <button className="btn-primary w-full mt-4" disabled={!b.ok} onClick={onNext}>{b.ok ? 'Ver el mapeo de cuentas' : 'Corrige los libros para continuar'}</button>
      </aside>
    </div>
  )
}

/* ------------------------------------------------------------------ mapeo */
function Mapping({ ws, onDone }: { ws: WS; onDone: () => void }) {
  const [rows, setRows] = useState<MappingRow[]>([])
  const [cat, setCat] = useState<Catalog | null>(null)
  const [notas, setNotas] = useState<string[]>([])
  const [edits, setEdits] = useState<Record<string, { category: string; concept: string }>>({})
  const [showAll, setShowAll] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    api.mapping(ws.id).then(setRows)
    api.wsCatalog(ws.id).then(setCat)
    api.alta(ws.id).then((a) => setNotas(a.notas ?? [])).catch(() => setNotas([]))
  }, [ws.id])
  const flagged = rows.filter((r) => r.flagged)
  const visible = showAll ? rows : flagged
  const isPL = (c: string) => !!cat && Object.values(cat.pl).some((l) => l.some((x) => x.category === c))

  const val = (r: MappingRow) => edits[r.code] ?? { category: r.category, concept: r.concept }
  const set = (r: MappingRow, p: Partial<{ category: string; concept: string }>) => setEdits({ ...edits, [r.code]: { ...val(r), ...p } })

  const save = async (codes: string[]) => {
    setBusy(true); setErr('')
    try {
      await api.saveMapping(ws.id, codes.map((code) => { const r = rows.find((x) => x.code === code)!; return { code, ...val(r) } }))
      setRows(await api.mapping(ws.id))
      setEdits({})
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const build = async () => {
    setBusy(true); setErr('')
    try {
      if (Object.keys(edits).length) await save(Object.keys(edits))
      await api.buildModel(ws.id); onDone()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  const stats = useMemo(() => ({
    total: rows.length,
    ia: rows.filter((r) => r.source === 'ia').length,
    cliente: rows.filter((r) => r.source === 'cliente').length,
  }), [rows])
  const porIA = ws.stats?.metodo_mapeo === 'ia'

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="font-semibold">Cómo acomodamos tus cuentas</h2>
          <p className="text-sm text-ink-2 mt-1">
            {porIA
              ? `Nuestro agente clasificó ${stats.total} cuentas siguiendo el criterio de los analistas de Monthly${stats.ia < stats.total ? ` (${stats.total - stats.ia - stats.cliente} con una categoría segura)` : ''}.`
              : `Clasificamos ${stats.total} cuentas con las reglas del catálogo contable.`}
            {stats.cliente ? ` ${stats.cliente} las ajustaste tú.` : ''} No tienes que aprobar nada; si quieres, puedes cambiar cualquiera.
          </p>
        </div>
        <label className="text-sm flex items-center gap-2"><input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Ver todas</label>
      </div>

      {notas.length > 0 && (
        <div className="card p-5 mt-6 text-sm">
          <p className="font-semibold">Lo que notó el agente</p>
          <ul className="mt-2 list-disc pl-5 space-y-1 text-ink-2">{notas.map((n) => <li key={n}>{n}</li>)}</ul>
        </div>
      )}

      {flagged.length === 0 && !showAll && (
        <div className="card p-6 mt-6 text-sm">Todas tus cuentas quedaron clasificadas con confianza. Tu modelo está listo.</div>
      )}
      {flagged.length > 0 && !showAll && (
        <p className="text-sm text-ink-2 mt-6">
          {flagged.length} {flagged.length === 1 ? 'cuenta quedó' : 'cuentas quedaron'} en una categoría segura (debajo del EBITDA o la que dan las reglas).
          El modelo ya las incluye; un analista de Monthly las revisa después.
        </p>
      )}

      {visible.length > 0 && (
        <div className="card mt-4 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-ink-2 border-b border-line">
              <tr><th className="p-3 font-semibold">Cuenta</th><th className="p-3 font-semibold">Categoría del modelo</th><th className="p-3 font-semibold">Concepto</th><th className="p-3 font-semibold text-right">Origen</th></tr>
            </thead>
            <tbody>
              {visible.map((r) => {
                const v = val(r)
                return (
                  <tr key={r.code} className="border-b border-line last:border-0 align-top">
                    <td className="p-3 min-w-56">
                      <div className="num text-xs text-ink-2">{r.code}</div>
                      <div>{r.name}</div>
                      <div className="text-xs text-ink-2 mt-1">{r.flagged ? r.flag_reason : r.reason}</div>
                    </td>
                    <td className="p-3 min-w-64">
                      <select className="input" value={v.category} onChange={(e) => set(r, { category: e.target.value })}>
                        {cat && Object.entries(cat.pl).map(([sec, l]) => (
                          <optgroup key={sec} label={`Resultados · ${sec}`}>{l.map((x) => <option key={x.category}>{x.category}</option>)}</optgroup>
                        ))}
                        {cat && Object.entries(cat.bs).map(([g, l]) => (
                          <optgroup key={g} label={`Balance · ${g}`}>{l.map((x) => <option key={x}>{x}</option>)}</optgroup>
                        ))}
                      </select>
                    </td>
                    <td className="p-3 min-w-48">
                      {isPL(v.category)
                        ? <input className="input" value={v.concept} onChange={(e) => set(r, { concept: e.target.value })} />
                        : <span className="text-xs text-ink-2">No aplica en balance</span>}
                    </td>
                    <td className="p-3 text-right whitespace-nowrap text-xs">
                      <span className={r.flagged ? 'text-warn' : r.source === 'cliente' ? 'text-good' : 'text-ink-2'}>
                        {r.source === 'cliente' ? 'Tú' : r.flagged ? 'Categoría segura' : r.source === 'ia' ? 'Agente' : 'Reglas'}
                      </span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {err && <p className="text-sm text-bad mt-4">{err}</p>}
      <div className="mt-6 flex flex-wrap gap-3 justify-end">
        {Object.keys(edits).length > 0 && (
          <button className="btn-ghost" disabled={busy} onClick={() => save(Object.keys(edits))}>Guardar cambios ({Object.keys(edits).length})</button>
        )}
        <button className="btn-primary" disabled={busy} onClick={build}>{busy ? 'Calculando…' : Object.keys(edits).length ? 'Guardar y recalcular mi modelo' : 'Ver mi modelo'}</button>
      </div>
    </div>
  )
}

/* -------------------------------------------------------- adelanto y pago */
function PreviewView({ ws, onPaid }: { ws: WS; onPaid: () => void }) {
  const [p, setP] = useState<Preview | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { api.preview(ws.id).then(setP) }, [ws.id])
  if (!p) return null
  const pay = async () => { setBusy(true); try { await api.checkout(ws.id); onPaid() } finally { setBusy(false) } }
  return (
    <div className="grid gap-6 md:grid-cols-[1fr_320px]">
      <div className="space-y-4">
        <div>
          <h2 className="font-semibold">Tu modelo está listo · {monthLabel(p.month)}</h2>
          <p className="text-sm text-ink-2 mt-1">Calculamos {p.months} meses. El balance {p.checks.balance_cuadra ? 'cuadra' : 'NO cuadra'} y el flujo {p.checks.flujo_cuadra ? 'cuadra' : 'NO cuadra'} contra bancos.</p>
        </div>
        {p.metodo_mapeo === 'reglas' && (
          <div className="card p-4 text-sm border border-warn/40">
            <span className="font-semibold text-warn">Clasificación preliminar.</span> Tus cuentas se acomodaron con reglas, sin el
            agente de IA, así que el margen y el EBITDA pueden cambiar. {p.marcadas ? `${p.marcadas} cuentas quedaron marcadas para revisión.` : ''}
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-3">
          <Tile k="Ingreso del mes" v={`$${money(p.open['Ingreso'])}`} />
          <Tile k="Utilidad bruta" v={`$${money(p.open['Utilidad bruta'])}`} />
          <Tile k="Margen bruto" v={pct(p.open['Gross Margin'])} />
        </div>
        <BarChart title="Ingreso por mes" data={p.series.map((s) => ({ month: s.month, value: s.Ingreso }))} />
        <div className="card p-5">
          <p className="text-sm font-semibold">Se desbloquea con tu plataforma</p>
          <ul className="mt-3 grid gap-2 sm:grid-cols-2 text-sm">
            {p.locked.map((l) => (
              <li key={l} className="flex items-center gap-2"><span aria-hidden className="text-ink-2">🔒</span>
                <span>{l}</span><span className="ml-auto h-3 w-16 rounded bg-line" aria-hidden /></li>
            ))}
          </ul>
        </div>
      </div>
      <aside className="rounded-2xl bg-brand-panel text-white p-6 h-fit shadow-[0_20px_40px_-22px_rgb(61_82_255/0.9)]">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-white/75">Monthly</p>
        <p className="text-4xl font-semibold mt-1 num">${p.price_mxn.toLocaleString('es-MX')} <span className="text-sm font-normal text-white/70">MXN / mes</span></p>
        <p className="text-sm text-white/80 mt-2">Modelo completo mes a mes, indicadores, descarga del input para Excel y actualización cada mes al subir tus libros.</p>
        <button className="btn-light w-full mt-5" disabled={busy} onClick={pay}>{busy ? 'Procesando…' : 'Pagar y desbloquear'}</button>
        <p className="text-xs text-white/60 mt-3">MVP: el pago está simulado. Aquí va Stripe o Mercado Pago.</p>
      </aside>
    </div>
  )
}

const Tile = ({ k, v }: { k: string; v: string }) => (
  <div className="card accent-bar p-4"><div className="text-xs text-ink-2">{k}</div><div className="text-xl font-semibold num mt-1">{v}</div></div>
)
