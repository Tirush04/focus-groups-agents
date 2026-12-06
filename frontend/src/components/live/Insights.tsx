import type { Highlight, Persona } from '../../api'
import { mood } from '../../liveRoom'
import type { StudyState } from '../../studyState'
import { Surface } from './shared'

const STYLE = { good: ['text-emerald-800', 'border-emerald-500'], bad: ['text-rose-800', 'border-rose-500'], idea: ['text-zinc-900', 'border-zinc-900'] }

function Group({ title, kind, items, personas, className = '' }:
  { title: string; kind: Highlight['kind']; items: Highlight[]; personas: Persona[]; className?: string }) {
  return (
    <div className={className}>
      <h3 className={`text-sm font-semibold ${STYLE[kind][0]}`}>{title} <span className="font-normal text-zinc-400">({items.length})</span></h3>
      <ul className="mt-2 space-y-3">
        {items.map(h => (
          <li key={`${h.persona}|${h.quote}`} className={`pop-in border-l-2 pl-3 ${STYLE[kind][1]}`}>
            <p className="text-sm font-medium">{h.label}</p>
            <p className="text-sm text-zinc-500">“{h.quote}” <span className="whitespace-nowrap">— {personas[h.persona]?.name.split(' ')[0]}</span></p>
          </li>
        ))}
        {!items.length && <li className="text-sm text-zinc-400">Nothing yet</li>}
      </ul>
    </div>
  )
}

/** Two bars scaled from opposite ends: transform only, so it stays smooth while the page is busy. */
function Meter({ good, bad }: { good: number; bad: number }) {
  const total = good + bad
  const bar = (share: number, side: string, color: string) => (
    <span className={`absolute inset-0 transition-transform duration-700 ${side} ${color}`} style={{ transform: `scaleX(${share})` }} />
  )
  return (
    <div className="relative mt-3 h-2 overflow-hidden rounded-full bg-zinc-200" aria-hidden>
      {total > 0 && bar(bad / total, 'origin-left', 'bg-rose-400')}
      {total > 0 && bar(good / total, 'origin-right', 'bg-emerald-500')}
    </div>
  )
}

export default function Insights({ s }: { s: StudyState }) {
  const m = mood(s.highlights)
  const of = (kind: Highlight['kind']) => s.highlights.filter(h => h.kind === kind)
  return (
    <Surface label="What they're saying">
      <div className="flex items-baseline justify-between">
        <p className="text-sm text-zinc-600" aria-live="polite">Room mood: <b className="text-zinc-900">{m.label}</b></p>
        <p className="text-xs tabular-nums text-zinc-500">{m.good} good · {m.bad} bad · {m.idea} ideas</p>
      </div>
      <Meter good={m.good} bad={m.bad} />
      {s.highlights.length === 0 ? (
        <div className="mt-5">
          <p className="text-sm text-zinc-500">Good and bad points show up here as panelists speak.</p>
          <div className="mt-3 space-y-2" aria-hidden>{[3 / 4, 1 / 2, 2 / 3].map(w => <div key={w} className="soft-pulse h-3 rounded bg-zinc-100" style={{ width: `${w * 100}%` }} />)}</div>
        </div>
      ) : (
        <>
          <div className="mt-5 grid gap-6 sm:grid-cols-2">
            <Group title="Good" kind="good" items={of('good')} personas={s.personas} />
            <Group title="Bad" kind="bad" items={of('bad')} personas={s.personas} />
          </div>
          <Group title="Your app could be…" kind="idea" items={of('idea')} personas={s.personas} className="mt-6" />
        </>
      )}
    </Surface>
  )
}
