import { useState } from 'react'

const domainOf = (w?: string) =>
  (w || '').trim().toLowerCase().replace(/^(https?:\/\/)?(www\.)?/, '').split('/')[0]

/** Logo de la empresa a partir de su sitio web; si no hay o no carga, su inicial en azul. */
export default function Logo({ name, website, size = 24, className = '' }: { name: string; website?: string; size?: number; className?: string }) {
  const d = domainOf(website)
  const [step, setStep] = useState(0) // 0: favicon grande, 1: favicon alterno, 2: inicial
  const srcs = d ? [`https://www.google.com/s2/favicons?domain=${d}&sz=128`, `https://icons.duckduckgo.com/ip3/${d}.ico`] : []
  const style = { width: size, height: size }
  if (!d || step >= srcs.length) {
    return (
      <span style={{ ...style, fontSize: size * 0.45 }} className={`grid shrink-0 place-items-center rounded-md bg-brand font-semibold text-white ${className}`}>
        {(name || '?').charAt(0).toLowerCase()}
      </span>
    )
  }
  return (
    <img
      src={srcs[step]}
      alt=""
      style={style}
      className={`shrink-0 rounded-md bg-white object-contain ring-1 ring-line ${className}`}
      onError={() => setStep((s) => s + 1)}
      // Google regresa un globo genérico de 16px cuando no hay icono: lo tratamos como "sin logo"
      onLoad={(e) => { if ((e.currentTarget as HTMLImageElement).naturalWidth <= 16) setStep((s) => s + 1) }}
    />
  )
}
