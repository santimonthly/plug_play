export type Company = {
  slug: string; name: string; legal_name?: string; industry: string; city: string; state: string
  size: string; website: string; source: string
  activity?: string; tag?: string; emoji?: string; sector?: string; description?: string; industry_definition?: string
  logo_domain?: string; logo_url?: string; brand?: string; brand_name?: string; units?: number; grouped?: boolean
  linkedin_url?: string; linkedin_industry?: string; linkedin_employees?: string; description_source?: string
}

export type Workspace = {
  id: string; company_slug: string; claimant: { name: string; email: string; role: string }
  verified: boolean; files: { name: string; kind: 'mayor' | 'saldos'; size: number }[]
  step: 'subir' | 'validacion' | 'mapeo' | 'adelanto' | 'plataforma'; paid: boolean
  stats?: { empresa_en_libros?: string; cuentas: number; movimientos: number; meses: string[]; a_revisar: number; mapeadas: number; marcadas?: number; metodo_mapeo?: 'ia' | 'reglas'; formato?: string }
  company?: Company
}

export type Check = { id: string; label: string; status: 'ok' | 'warn' | 'error'; detail: string }

export type MappingRow = {
  code: string; name: string; kind: string; section: string; category: string; segment: string
  concept: string; confidence: number; reason: string; source: string; needs_review: boolean
  confirmed: boolean; candidates: { category: string; confidence: number; reason: string }[]; total: number
  flagged?: boolean; flag_reason?: string
}

export type Catalog = {
  pl: Record<string, { category: string; segment: string }[]>
  bs: Record<string, string[]>
  review_threshold: number
}

export type Preview = {
  month: string; months: number; open: Record<string, number>; series: { month: string; Ingreso: number }[]
  locked: string[]; paid: boolean; price_mxn: number; checks: Record<string, boolean>
  metodo_mapeo?: 'ia' | 'reglas'; marcadas?: number
}

type Vals = Record<string, number>
export type ModelResult = {
  months: string[]
  summary: Record<string, Vals>
  pl: { section: string; categories: { category: string; segment: string; values: Vals; concepts: { concept: string; values: Vals }[] }[] }[]
  balance: Record<string, Vals>
  cashflow: Record<string, Vals>
  kpis: Record<string, Record<string, number | null>>
  checks: Record<string, boolean>
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api${path}`, init)
  if (!r.ok) {
    let msg = `Error ${r.status}`
    try { msg = (await r.json()).detail ?? msg } catch { /* sin cuerpo */ }
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg))
  }
  return r.json()
}

const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})

export const api = {
  companies: (q: string) => req<{ total: number; items: Company[] }>(`/companies?q=${encodeURIComponent(q)}`),
  company: (slug: string) => req<Company>(`/companies/${slug}`),
  units: (slug: string) => req<{ brand: string; items: { slug: string; name: string; legal_name: string; activity: string; size: string }[] }>(`/companies/${slug}/units`),
  claim: (slug: string, body: { name: string; email: string; role: string }) => req<Workspace>(`/companies/${slug}/claim`, json('POST', body)),
  workspace: (id: string) => req<Workspace>(`/workspaces/${id}`),
  upload: (id: string, files: File[], kind: 'mayor' | 'saldos') => {
    const fd = new FormData()
    files.forEach((f) => fd.append('files', f))
    fd.append('kind', kind)
    return req<Workspace>(`/workspaces/${id}/files`, { method: 'POST', body: fd })
  },
  deleteFile: (id: string, name: string) => req<Workspace>(`/workspaces/${id}/files/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  process: (id: string) => req<{ workspace: Workspace; checks: Check[]; ok: boolean; notas?: string[] }>(`/workspaces/${id}/process`, { method: 'POST' }),
  balanza: (id: string) => req<{ months: string[]; checks: Check[]; ok: boolean; has_opening: boolean }>(`/workspaces/${id}/balanza`),
  catalog: () => req<Catalog>('/catalog'),
  wsCatalog: (id: string) => req<Catalog>(`/workspaces/${id}/catalog`),
  alta: (id: string) => req<{ metodo: 'ia' | 'reglas'; notas: string[]; avisos: string[]; lector: string[]; marcadas: MappingRow[] }>(`/workspaces/${id}/alta`),
  mapping: (id: string) => req<MappingRow[]>(`/workspaces/${id}/mapping`),
  saveMapping: (id: string, edits: { code: string; category: string; concept: string }[]) =>
    req<{ pending: number; updated: number }>(`/workspaces/${id}/mapping`, json('PUT', edits)),
  buildModel: (id: string) => req<Preview>(`/workspaces/${id}/model`, { method: 'POST' }),
  preview: (id: string) => req<Preview>(`/workspaces/${id}/preview`),
  checkout: (id: string) => req<Workspace>(`/workspaces/${id}/checkout`, { method: 'POST' }),
  model: (id: string) => req<ModelResult>(`/workspaces/${id}/model`),
  inputUrl: (id: string) => `/api/workspaces/${id}/export/input.csv`,
}
