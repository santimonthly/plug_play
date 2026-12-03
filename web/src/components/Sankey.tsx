import { useState } from 'react'

export type SNode = { id: string; label: string; col: number; value: number; color: string }
export type SLink = { source: string; target: string; value: number }

/** Diagrama de flujo (Sankey) del estado de resultados, dibujado en SVG sin dependencias. */
export default function Sankey({ nodes, links, base, height = 560 }: { nodes: SNode[]; links: SLink[]; base: number; height?: number }) {
  const [hover, setHover] = useState<string | null>(null)
  const W = 1440, padT = 20, padB = 20, nodeW = 16, gap = 18
  const cols = Math.max(...nodes.map((n) => n.col)) + 1
  const colX = (c: number) => 20 + c * ((W - 250) / Math.max(1, cols - 1))

  // Escala: la columna más cargada llena el alto disponible
  const byCol: SNode[][] = Array.from({ length: cols }, () => [])
  nodes.forEach((n) => byCol[n.col].push(n))
  const k = Math.min(
    ...byCol.filter((c) => c.length).map((c) => (height - padT - padB - gap * (c.length - 1)) / c.reduce((s, n) => s + n.value, 0)),
  )
  const pos: Record<string, { x: number; y: number; h: number; out: number; inn: number }> = {}
  byCol.forEach((col) => {
    let yy = padT
    col.forEach((n) => {
      const h = Math.max(3, n.value * k)
      pos[n.id] = { x: colX(n.col), y: yy, h, out: 0, inn: 0 }
      yy += h + gap
    })
  })
  const color = Object.fromEntries(nodes.map((n) => [n.id, n.color]))

  const bands = links.filter((l) => l.value > 0 && pos[l.source] && pos[l.target]).map((l) => {
    const s = pos[l.source], t = pos[l.target]
    const w = Math.max(1, l.value * k)
    const y0 = s.y + s.out, y1 = t.y + t.inn
    s.out += w
    t.inn += w
    const x0 = s.x + nodeW, x1 = t.x, mx = (x0 + x1) / 2
    const d = `M${x0},${y0} C${mx},${y0} ${mx},${y1} ${x1},${y1} L${x1},${y1 + w} C${mx},${y1 + w} ${mx},${y0 + w} ${x0},${y0 + w} Z`
    return { key: `${l.source}>${l.target}`, d, fill: color[l.target], ids: [l.source, l.target] }
  })

  const fmt = (v: number) => `$${(v / 1e6).toFixed(2)}M (${base ? ((v / base) * 100).toFixed(1) : '0.0'}%)`

  // Etiquetas: se empujan hacia abajo si chocan con la anterior de la misma columna
  const labels: { n: SNode; x: number; y: number }[] = []
  byCol.forEach((col) => {
    let lastY = -Infinity
    col.forEach((n) => {
      const p = pos[n.id]
      const yy = Math.max(p.y + Math.min(p.h / 2, 18), lastY + 34)
      lastY = yy
      labels.push({ n, x: p.x + nodeW + 8, y: yy })
    })
  })

  return (
    <svg viewBox={`0 0 ${W} ${height + 30}`} className="w-full" role="img" aria-label="Flujo del estado de resultados">
      {bands.map((b) => (
        <path key={b.key} d={b.d} fill={b.fill}
          opacity={hover == null ? 0.35 : b.ids.includes(hover) ? 0.6 : 0.12}
          style={{ transition: 'opacity .15s' }} />
      ))}
      {nodes.map((n) => {
        const p = pos[n.id]
        return (
          <rect key={n.id} x={p.x} y={p.y} width={nodeW} height={p.h} fill={n.color}
            onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)} />
        )
      })}
      {labels.map(({ n, x, y }) => (
        <g key={n.id} onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
          <text x={x} y={y} fontSize={15} fill="#10143a" fontWeight={600} paintOrder="stroke" stroke="#fff" strokeWidth={4}>{n.label.length > 30 ? n.label.slice(0, 29) + '…' : n.label}</text>
          <text x={x} y={y + 16} fontSize={12.5} fill="#5d6385" paintOrder="stroke" stroke="#fff" strokeWidth={4} className="num">{fmt(n.value)}</text>
        </g>
      ))}
    </svg>
  )
}
