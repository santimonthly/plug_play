import { useState } from 'react'

const domainOf = (w?: string) =>
  (w || '').trim().toLowerCase().replace(/^(https?:\/\/)?(www\.?)?/, '').split(/[/?#:]/)[0]

/**
 * Logo de la empresa, en orden:
 * 1) logo scrapeado (Supabase Storage)  2) favicon del dominio (propio o heredado de su marca)
 * 3) emoji de su industria  4) inicial.
 */
export default function Logo({ name, logoUrl, domain, website, emoji, size = 24, className = '' }: {
  name: string; logoUrl?: string; domain?: string; website?: string; emoji?: string; size?: number; className?: string
}) {
  const d = domainOf(domain || website)
  const srcs = [
    ...(logoUrl ? [logoUrl] : []),
    ...(d ? [`https://www.google.com/s2/favicons?domain=${d}&sz=128`, `https://icons.duckduckgo.com/ip3/${d}.ico`] : []),
  ]
  const [step, setStep] = useState(0)
  const style = { width: size, height: size }
  if (step >= srcs.length) {
    return emoji ? (
      <span style={{ ...style, fontSize: size * 0.55 }} className={`grid shrink-0 place-items-center rounded-md bg-[#eef0fb] ${className}`} aria-hidden>{emoji}</span>
    ) : (
      <span style={{ ...style, fontSize: size * 0.45 }} className={`grid shrink-0 place-items-center rounded-md bg-brand font-semibold text-white ${className}`} aria-hidden>
        {(name || '?').charAt(0).toLowerCase()}
      </span>
    )
  }
  const isFavicon = srcs[step] !== logoUrl
  return (
    <img
      key={srcs[step]}
      src={srcs[step]}
      alt=""
      style={style}
      className={`shrink-0 rounded-md bg-white object-contain ring-1 ring-line ${className}`}
      onError={() => setStep((s) => s + 1)}
      // El globo genérico de Google mide 16px: se trata como "sin logo"
      onLoad={(e) => { if (isFavicon && (e.currentTarget as HTMLImageElement).naturalWidth <= 16) setStep((s) => s + 1) }}
    />
  )
}
