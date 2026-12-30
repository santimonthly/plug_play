import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, type Company as C } from '../api'
import Logo from '../components/Logo'

const Row = ({ k, v }: { k: string; v?: string }) => (
  <div className="flex justify-between gap-6 py-2 border-b border-line last:border-0 text-sm">
    <span className="text-ink-2">{k}</span><span className="text-right">{v || '—'}</span>
  </div>
)

export default function Company() {
  const { slug = '' } = useParams()
  const [c, setC] = useState<C | null>(null)
  const [err, setErr] = useState('')
  const [units, setUnits] = useState<{ slug: string; name: string; legal_name: string; activity: string; size: string }[]>([])
  useEffect(() => {
    setC(null); setUnits([])
    api.company(slug).then((x) => { setC(x); if (x.brand && (x.units ?? 0) > 1) api.units(slug).then((u) => setUnits(u.items)).catch(() => {}) }).catch((e) => setErr(e.message))
  }, [slug])
  if (err) return <div className="mx-auto max-w-3xl px-6 py-14 text-bad">{err}</div>
  if (!c) return null
  return (
    <div className="mx-auto max-w-5xl px-6 py-12 grid gap-8 md:grid-cols-[1fr_320px]">
      <div>
        <p className="label">Perfil de empresa</p>
        <div className="mt-2 flex items-center gap-4">
          <Logo name={c.name} logoUrl={c.logo_url} domain={c.logo_domain} website={c.website} emoji={c.emoji} size={64} className="!rounded-2xl" />
          <div className="min-w-0">
            <h1 className="text-4xl sm:text-5xl font-semibold tracking-tight text-gradient pb-1 leading-tight">{c.name}</h1>
            <p className="text-ink-2 mt-0.5">{c.emoji ? `${c.emoji} ` : ''}{c.industry}{c.tag && c.tag !== c.industry ? ` · ${c.tag}` : ''}</p>
          </div>
        </div>
        {(c.description || c.activity) && (
          <div className="card p-5 mt-6">
            <p className="label">A qué se dedica</p>
            {c.description ? (
              <>
                <p className="mt-2 text-[17px] text-ink">{c.description}</p>
                <p className="mt-2 text-xs text-ink-2">
                  {c.description_source === 'linkedin'
                    ? <>Según su página de LinkedIn{c.linkedin_url ? <> (<a href={c.linkedin_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-brand">ver</a>)</> : ''}.</>
                    : <>Según su sitio web{c.logo_domain ? ` (${c.logo_domain})` : ''}.</>}
                </p>
              </>
            ) : (
              <p className="mt-2 text-[17px] text-ink">{c.activity}<span className="block mt-1 text-xs text-ink-2">Actividad registrada en el DENUE (INEGI). Aún no tenemos información de su sitio web.</span></p>
            )}
            {c.description && c.activity && <p className="mt-2 text-sm text-ink-2">Actividad registrada: {c.activity}</p>}
          </div>
        )}
        <div className="card p-5 mt-4">
          <Row k="Sector" v={c.sector} />
          <Row k="Industria" v={c.industry} />
          {c.linkedin_industry && <Row k="Industria (LinkedIn)" v={c.linkedin_industry} />}
          <Row k="Tamaño" v={c.size} />
          {c.linkedin_employees && <Row k="Personas en LinkedIn" v={c.linkedin_employees} />}
          <Row k="Sitio web" v={c.website} />
          {c.linkedin_url && (
            <div className="flex justify-between gap-6 py-2 border-b border-line last:border-0 text-sm">
              <span className="text-ink-2">LinkedIn</span>
              <a href={c.linkedin_url} target="_blank" rel="noopener noreferrer" className="text-right truncate hover:text-brand underline">
                {c.linkedin_url.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '')}
              </a>
            </div>
          )}
          <Row k="Razón social" v={c.legal_name} />
          {(c.city || c.state) && <Row k="Ubicación" v={[c.city, c.state].filter(Boolean).join(', ')} />}
        </div>
        {units.length > 1 && (
          <div className="card p-5 mt-4">
            <p className="label">Unidades de {c.brand_name} en el directorio · {c.units}</p>
            <ul className="mt-3 divide-y divide-line">
              {units.map((u) => (
                <li key={u.slug}>
                  <Link to={`/empresa/${u.slug}`} className={`flex items-center justify-between gap-4 py-2.5 text-sm hover:text-brand ${u.slug === c.slug ? 'font-semibold text-brand' : ''}`}>
                    <span className="min-w-0"><span className="block truncate">{u.name}</span><span className="block truncate text-xs text-ink-2">{u.legal_name}</span></span>
                    <span className="shrink-0 text-xs text-ink-2">{u.size}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="text-xs text-ink-2 mt-3">
          Fuente: {c.source}{c.linkedin_url ? ' y LinkedIn' : ''}. Solo mostramos datos públicos. La información financiera que subas es privada y nunca aparece aquí.
        </p>
        <div className="card p-5 mt-6 bg-brand-40/10 border-brand-40">
          <p className="font-semibold">Compárate con empresas como la tuya</p>
          <p className="text-sm text-ink-2 mt-1">Próximamente: márgenes y días de cobro de empresas de {(c.industry || 'tu industria').toLowerCase()}, siempre agregados y anónimos.</p>
        </div>
      </div>
      <aside className="rounded-2xl bg-brand-panel text-white p-6 h-fit shadow-[0_20px_40px_-22px_rgb(61_82_255/0.9)]">
        <p className="text-xl font-semibold">¿Es tu empresa?</p>
        <p className="text-white/85 mt-2">
          Reclama el perfil, sube tus libros contables y recibe tu modelo financiero: estado de resultados, balance,
          flujo de efectivo e indicadores mes a mes.
        </p>
        <Link to={`/reclamar/${c.slug}`} className="btn-light w-full mt-5">Reclamar perfil →</Link>
        <Link to={`/eliminar`} className="block text-center text-xs text-white/70 mt-3 hover:underline" onClick={(e) => { e.preventDefault(); alert('En producción: formulario para solicitar que se elimine este perfil.') }}>
          Solicitar eliminar este perfil
        </Link>
      </aside>
    </div>
  )
}
