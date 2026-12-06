import type { Persona } from '../../api'
import type { StudyState } from '../../studyState'
import { Avatar } from './shared'

/** One seat per panelist, empty until recruited. */
export default function Seats({ s }: { s: StudyState }) {
  const total = Math.max(s.panelSize, s.personas.length)
  if (!total) return null
  return (
    <ul aria-label="The panel" className="flex flex-wrap gap-2">
      {Array.from({ length: total }, (_, i) => s.personas[i] as Persona | undefined).map((p, i) => (
        <li key={i} className={p ? 'pop-in' : ''}>
          {p ? <Avatar p={p} ring={s.speaker === i && i in s.live} /> : <span className="soft-pulse block size-9 rounded-full border border-dashed border-zinc-300" />}
          {p && <span className="sr-only">{p.name}</span>}
        </li>
      ))}
    </ul>
  )
}

export function PanelCards({ personas }: { personas: Persona[] }) {
  return (
    <ul className="grid gap-3 pb-3 pt-2 sm:grid-cols-2">
      {personas.map((p, i) => (
        <li key={i} className="rounded-lg bg-zinc-50 p-3 text-sm">
          <p className="font-medium">{p.name}, {p.age}</p>
          <p className="text-zinc-500">{p.occupation} · {p.location}</p>
          <p className="mt-1 text-xs text-zinc-500">{p.segment} · {p.stance}</p>
        </li>
      ))}
    </ul>
  )
}
