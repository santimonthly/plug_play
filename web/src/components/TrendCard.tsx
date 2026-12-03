import { monthLabel } from '../fmt'

export const M = (v: number) => (v / 1e6).toFixed(2)

/** Tarjeta "Resultados | Tendencia": cifra del mes, cambio vs. mes anterior, barras con valor y YoY. */
export default function TrendCard({
  label, color, series, yoyBase,
}: {
  label: string
  color: string
  series: { month: string; value: number }[]
  yoyBase: number | null
}) {
  const last = series[series.length - 1]?.value ?? 0
  const prev = series.length > 1 ? series[series.length - 2].value : null
  const diff = prev == null ? null : last - prev
  const yoy = yoyBase ? (last - yoyBase) / Math.abs(yoyBase) : null

  const W = 360, H = 170, top = 22, bottom = 54, padX = 4
  const vals = series.map((s) => s.value)
  const max = Math.max(0, ...vals), min = Math.min(0, ...vals)
  const span = max - min || 1
  const y = (v: number) => top + (H - top - bottom) * (1 - (v - min) / span)
  const slot = (W - padX * 2) / Math.max(1, series.length)
  const bw = slot * 0.7

  return (
    <div className="card p-5 flex flex-col">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[28px] leading-none font-semibold text-ink num">{M(last)} M</div>
          <div className="text-[15px] font-semibold mt-1.5" style={{ color: '#3d4577' }}>{label}</div>
        </div>
        {diff != null && (
          <span className="rounded-full bg-paper border border-line px-2.5 py-0.5 text-xs text-ink-2 num whitespace-nowrap">
            {diff >= 0 ? '↑' : '↓'} {M(diff)} M
          </span>
        )}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full mt-3" role="img" aria-label={`${label} por mes`}>
        {series.map((s, i) => {
          const cx = padX + slot * i + slot / 2
          const y0 = y(0), yv = y(s.value)
          const h = Math.max(2, Math.abs(yv - y0))
          const yTop = s.value >= 0 ? y0 - h : y0
          const [mes, anio] = monthLabel(s.month).split('-')
          return (
            <g key={s.month}>
              <rect x={cx - bw / 2} y={yTop} width={bw} height={h} rx={2} fill={color} />
              <text x={cx} y={s.value >= 0 ? yTop - 5 : yTop + h + 12} textAnchor="middle" fontSize={11.5} fill="#10143a" className="num">
                {M(s.value)}
              </text>
              <text x={cx} y={H - 18} textAnchor="middle" fontSize={11} fill="#3d4577">{mes.charAt(0).toUpperCase() + mes.slice(1)}</text>
              <text x={cx} y={H - 4} textAnchor="middle" fontSize={11} fill="#3d4577">20{anio}</text>
            </g>
          )
        })}
        <line x1={padX} x2={W - padX} y1={y(0)} y2={y(0)} stroke="#10143a" strokeWidth={1} />
      </svg>
      <div className="mt-3">
        <span className="rounded-full bg-paper border border-line px-2.5 py-0.5 text-[11px] text-ink-2 num">
          YoY {yoy == null ? '—' : `${(yoy * 100).toFixed(2)}%`}
        </span>
      </div>
    </div>
  )
}
