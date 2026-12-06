import type { ReactNode } from 'react'
import type { Persona } from '../../api'

export const initials = (name: string) => name.split(' ').map(w => w[0]).slice(0, 2).join('')

export function Avatar({ p, ring }: { p: Persona; ring?: boolean }) {
  return (
    <span title={p.name} className={`grid size-9 shrink-0 place-items-center rounded-full bg-zinc-900 text-xs font-medium text-white ${ring ? 'ring-2 ring-zinc-900 ring-offset-2' : ''}`}>
      {initials(p.name)}
    </span>
  )
}

/** The one raised surface used for the room's main blocks. */
export function Surface({ label, children, className = '' }: { label: string; children: ReactNode; className?: string }) {
  return (
    <section aria-label={label} className={`rounded-2xl border border-zinc-200 bg-white p-5 shadow-soft ${className}`}>
      <p className="mb-3 text-xs font-medium uppercase tracking-wide text-zinc-500">{label}</p>
      {children}
    </section>
  )
}

export const usePrefersReducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ?? false

export const btn = 'min-h-11 rounded-lg border border-zinc-300 bg-white px-4 text-sm font-medium transition-transform hover:bg-zinc-100 active:scale-[0.98] disabled:opacity-50'
