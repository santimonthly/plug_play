const mxn0 = new Intl.NumberFormat('es-MX', { maximumFractionDigits: 0 })

export const money = (v: number | null | undefined) =>
  v == null ? '—' : Math.round(v) === 0 ? '0' : v < 0 ? `(${mxn0.format(Math.abs(v))})` : mxn0.format(v)

export const moneyShort = (v: number | null | undefined) => {
  if (v == null) return '—'
  const a = Math.abs(v)
  const s = a >= 1e6 ? `${(a / 1e6).toFixed(1)} M` : a >= 1e3 ? `${(a / 1e3).toFixed(0)} k` : a.toFixed(0)
  return `${v < 0 ? '−' : ''}$${s}`
}

export const pct = (v: number | null | undefined, d = 1) => (v == null ? '—' : `${(v * 100).toFixed(d)}%`)
export const num = (v: number | null | undefined, d = 2) => (v == null ? '—' : v.toFixed(d))

const MES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
export const monthLabel = (m: string) => {
  const [y, mo] = m.split('-')
  return `${MES[Number(mo) - 1]}-${y.slice(2)}`
}
