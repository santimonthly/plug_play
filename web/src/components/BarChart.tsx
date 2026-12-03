import { useState } from 'react'
import { monthLabel, money, moneyShort } from '../fmt'

/** Barras de una sola serie (sin leyenda: el título la nombra). Tooltip al pasar el mouse. */
export default function BarChart({ title, data, height = 180 }: { title: string; data: { month: string; value: number }[]; height?: number }) {
  const [hover, setHover] = useState<number | null>(null)
  const W = 640, H = height, padL = 56, padB = 22, padT = 8
  const vals = data.map((d) => d.value)
  const max = Math.max(0, ...vals), min = Math.min(0, ...vals)
  const span = max - min || 1
  const y = (v: number) => padT + (H - padT - padB) * (1 - (v - min) / span)
  const bw = (W - padL) / Math.max(1, data.length)
  const ticks = [max, (max + min) / 2, min].filter((v, i, a) => a.indexOf(v) === i)
  return (
    <figure className="card p-4">
      <figcaption className="text-sm font-semibold mb-2">{title}</figcaption>
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={title}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={padL} x2={W} y1={y(t)} y2={y(t)} stroke="#e4e6f2" strokeWidth={1} />
              <text x={padL - 8} y={y(t) + 4} textAnchor="end" fontSize={11} fill="#666">{moneyShort(t)}</text>
            </g>
          ))}
          <line x1={padL} x2={W} y1={y(0)} y2={y(0)} stroke="#bdbdb8" strokeWidth={1} />
          {data.map((d, i) => {
            const x = padL + i * bw + 1, w = Math.max(2, bw - 2) // 2px de separación entre barras
            const top = Math.min(y(d.value), y(0)), h = Math.max(1, Math.abs(y(d.value) - y(0)))
            const r = Math.min(4, w / 2, h)
            const up = d.value >= 0
            // extremo de datos redondeado (4px), anclado a la línea base
            const path = up
              ? `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + w - r} Q${x + w},${top} ${x + w},${top + r} V${top + h} Z`
              : `M${x},${top} V${top + h - r} Q${x},${top + h} ${x + r},${top + h} H${x + w - r} Q${x + w},${top + h} ${x + w},${top + h - r} V${top} Z`
            return (
              <g key={d.month} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={padL + i * bw} y={padT} width={bw} height={H - padT - padB} fill="transparent" />
                <path d={path} fill="#5366ff" opacity={hover == null || hover === i ? 1 : 0.45} />
                {(i % Math.ceil(data.length / 12) === 0) && (
                  <text x={x + w / 2} y={H - 6} textAnchor="middle" fontSize={11} fill="#666">{monthLabel(d.month)}</text>
                )}
              </g>
            )
          })}
        </svg>
        {hover != null && (
          <div className="pointer-events-none absolute -top-2 rounded-md bg-ink text-white text-xs px-2 py-1 num"
            style={{ left: `${((padL + (hover + 0.5) * bw) / W) * 100}%`, transform: 'translate(-50%,-100%)' }}>
            {monthLabel(data[hover].month)} · ${money(data[hover].value)}
          </div>
        )}
      </div>
    </figure>
  )
}
