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
    <div className="mx-auto max-w-6xl px-6 py-14">
      <div className="max-w-2xl">
        <h1 className="text-4xl font-semibold tracking-tight">Encuentra tu empresa. Ten tu modelo financiero hoy.</h1>
        <p className="mt-3 text-ink-2">
          Reclama el perfil de tu empresa, sube tus libros contables y en minutos tienes tu estado de resultados,
          balance, flujo e indicadores, armados con la metodología de Monthly.
        </p>
        <input
          autoFocus
          className="input mt-8 text-base py-3"
          placeholder="Busca por nombre, giro o ciudad…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <p className="mt-2 text-xs text-ink-2">{total} empresas</p>
      </div>
      <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((c) => (
          <Link key={c.slug} to={`/empresa/${c.slug}`} className="card p-4 hover:border-brand-2 transition">
            <div className="font-medium">{c.name}</div>
            <div className="text-sm text-ink-2 mt-1">{c.industry}</div>
            <div className="text-xs text-ink-2 mt-3">{[c.city, c.state].filter(Boolean).join(', ') || '—'} · {c.size || 'tamaño no disponible'}</div>
          </Link>
        ))}
      </div>
    </div>
  )
}
