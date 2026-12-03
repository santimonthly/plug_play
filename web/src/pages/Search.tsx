import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Company } from '../api'

export default function Search() {
  const [q, setQ] = useState('')
  const [items, setItems] = useState<Company[]>([])
  const [total, setTotal] = useState(0)

  useEffect(() => {
    const t = setTimeout(() => api.companies(q).then((r) => { setItems(r.items); setTotal(r.total) }).catch(() => {}), 150)
    return () => clearTimeout(t)
  }, [q])

  return (
    <div>
      <section className="bg-hero text-white -mt-[76px] pt-[76px]">
        <div className="mx-auto max-w-4xl px-6 pt-16 pb-32 text-center">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/40 px-5 py-1.5 text-[15px]">
            <span aria-hidden>✦</span> Tu modelo financiero en minutos <span aria-hidden>→</span>
          </span>
          <h1 className="mt-8 text-5xl sm:text-6xl font-semibold tracking-tight leading-[1.02]">
            Encuentra tu empresa.<br />Tus finanzas con <em className="text-gradient-light font-normal pr-1">superpoderes</em>
          </h1>
          <p className="mt-6 text-white/85 text-xl">
            Reclama tu perfil, sube tus libros contables y obtén estado de resultados, balance, flujo e indicadores.
          </p>
        </div>
      </section>
      <div className="mx-auto max-w-6xl px-6 -mt-16 pb-16">
        <div className="card p-2 pl-3 flex items-center gap-2 max-w-2xl mx-auto rounded-full">
          <span className="pl-3 text-ink-2" aria-hidden>⌕</span>
          <input
            autoFocus
            className="flex-1 bg-transparent py-3 text-base outline-none"
            placeholder="Busca tu empresa por nombre, giro o ciudad…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <span className="pr-3 text-xs text-ink-2 num">{total} empresas</span>
        </div>
        <h2 className="mt-14 text-center text-4xl font-semibold tracking-tight text-gradient">Empresas en Monthly</h2>
        <p className="text-center text-ink-2 mt-1 text-lg">¿Ves la tuya? Reclámala y arma su modelo.</p>
        <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((c) => (
            <Link key={c.slug} to={`/empresa/${c.slug}`} className="card accent-bar p-5 hover:-translate-y-0.5 hover:border-brand-40 transition">
              <div className="flex items-start justify-between gap-3">
                <div className="font-semibold">{c.name}</div>
                <span className="h-8 w-8 shrink-0 rounded-lg bg-brand-gradient grid place-items-center text-white text-xs font-semibold">{c.name.slice(0, 1)}</span>
              </div>
              <div className="text-sm text-ink-2 mt-1">{c.industry}</div>
              <div className="text-xs text-ink-2 mt-4">{[c.city, c.state].filter(Boolean).join(', ') || '—'} · {c.size || 'tamaño no disponible'}</div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  )
}
