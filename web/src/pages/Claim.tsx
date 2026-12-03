import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, type Company } from '../api'

export default function Claim() {
  const { slug = '' } = useParams()
  const nav = useNavigate()
  const [c, setC] = useState<Company | null>(null)
  const [f, setF] = useState({ name: '', email: '', role: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api.company(slug).then(setC) }, [slug])

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true); setErr('')
    try {
      const ws = await api.claim(slug, f)
      nav(`/w/${ws.id}`)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="mx-auto max-w-md px-6 py-14">
      <p className="label">Reclamar perfil</p>
      <h1 className="text-4xl font-semibold tracking-tight mt-1 text-gradient pb-1">{c?.name}</h1>
      <form onSubmit={submit} className="card border-gradient p-6 mt-6 space-y-4">
        <label className="block"><span className="text-sm">Tu nombre</span>
          <input className="input mt-1" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="block"><span className="text-sm">Correo de trabajo</span>
          <input className="input mt-1" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          <span className="text-xs text-ink-2">Si tu correo es del dominio de la empresa, te verificamos al instante.</span></label>
        <label className="block"><span className="text-sm">Puesto</span>
          <input className="input mt-1" placeholder="Director de finanzas, dueño…" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} /></label>
        {err && <p className="text-sm text-bad">{err}</p>}
        <button className="btn-primary w-full" disabled={busy}>{busy ? 'Creando…' : 'Continuar'}</button>
        <p className="text-xs text-ink-2">Al continuar aceptas el aviso de privacidad. Tus libros solo los ve tu equipo y Monthly.</p>
      </form>
    </div>
  )
}
