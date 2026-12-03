import type { Check } from '../api'

const ICON = { ok: '✓', warn: '!', error: '✕' } as const
const TONE = { ok: 'text-good border-mint/60 bg-mint/15', warn: 'text-warn border-warn/30 bg-warn/5', error: 'text-bad border-bad/30 bg-bad/5' } as const
const WORD = { ok: 'Correcto', warn: 'Revisar', error: 'Bloquea' } as const

export default function Checks({ checks }: { checks: Check[] }) {
  return (
    <ul className="space-y-2">
      {checks.map((c) => (
        <li key={c.id} className="card p-4 flex gap-3">
          <span className={`mt-0.5 h-6 w-6 shrink-0 rounded-full border text-xs font-semibold grid place-items-center ${TONE[c.status]}`} aria-hidden>{ICON[c.status]}</span>
          <div className="min-w-0">
            <div className="text-sm font-semibold">{c.label} <span className={`ml-2 text-xs font-normal ${TONE[c.status].split(' ')[0]}`}>{WORD[c.status]}</span></div>
            <div className="text-sm text-ink-2 mt-0.5 break-words">{c.detail}</div>
          </div>
        </li>
      ))}
    </ul>
  )
}
