import { useState } from 'react'
import { COMPLAINTS, loadGuess, reveal, saveGuess, type Guess } from '../../liveRoom'
import type { StudyState } from '../../studyState'
import { Surface } from './shared'

const chip = 'grid min-h-11 min-w-11 cursor-pointer place-items-center rounded-lg border border-zinc-300 bg-white px-3 text-sm font-medium transition-transform active:scale-[0.97] peer-checked:border-zinc-900 peer-checked:bg-zinc-900 peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-zinc-900'

function Choice({ name, value, checked, onChange, children }:
  { name: string; value: string; checked: boolean; onChange: () => void; children: string }) {
  return (
    <label className="block">
      <input type="radio" name={name} value={value} checked={checked} onChange={onChange} className="peer sr-only" />
      <span className={chip}>{children}</span>
    </label>
  )
}

/** The wait-time game: call the result before the panel votes, then see how well you read the room. */
export default function CallTheRoom({ id, s }: { id: number; s: StudyState }) {
  const [guess, setGuess] = useState<Guess>(() => loadGuess(id))
  const set = (g: Partial<Guess>) => { const next = { ...guess, ...g }; setGuess(next); saveGuess(id, next) }
  const named = (i: number) => s.personas[i]?.name ?? `#${i}`

  if (s.scores.length) {
    if (Object.values(guess).every(v => v === null)) return null
    const r = reveal(guess, s.scores)
    const rows = [
      { q: 'Average score', you: guess.avg ?? 'no call', actual: r.avg.actual, hit: r.avg.hit },
      { q: 'Toughest critic', you: guess.critic === null ? 'no call' : named(guess.critic), actual: r.critic.actual.map(named).join(' / '), hit: r.critic.hit },
      ...(r.complaint.actual ? [{ q: 'Biggest complaint', you: COMPLAINTS.find(c => c.id === guess.complaint)?.label.toLowerCase() ?? 'no call',
        actual: r.complaint.actual.map(a => COMPLAINTS.find(c => c.id === a)?.label.toLowerCase()).join(' / '), hit: r.complaint.hit }] : []),
    ]
    return (
      <Surface label="Call the room">
        <h2 className="text-lg font-semibold tracking-tight">You read the room: {r.hits} of {r.asked}</h2>
        <ul className="mt-3 divide-y divide-zinc-100 text-sm">
          {rows.map(row => (
            <li key={row.q} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2">
              <span className="font-medium">{row.q}</span>
              <span className="text-zinc-600">You said {row.you}; it was {row.actual}. <b className={row.hit ? 'text-emerald-800' : 'text-rose-800'}>{row.hit ? 'Right' : 'Missed'}</b></span>
            </li>
          ))}
        </ul>
      </Surface>
    )
  }

  const locked = s.phase === 'vote' || s.phase === 'report' || s.status === 'done' || s.status === 'failed'
  return (
    <Surface label="Call the room">
      <p className="text-sm text-zinc-600">{locked ? 'The vote is in, so your calls are locked. Results come with the report.' : 'Make your calls before the panel votes. How well do you know your customers?'}</p>
      <div className="mt-4 space-y-5">
        <fieldset disabled={locked} className="disabled:opacity-60"><legend className="mb-2 text-sm font-medium">Average score (1 = no way, 5 = {s.spec?.is_free ? 'count me in' : 'take my money'})</legend>
          <div className="flex flex-wrap gap-2">{[1, 2, 3, 4, 5].map(n => <Choice key={n} name="avg" value={String(n)} checked={guess.avg === n} onChange={() => set({ avg: n })}>{String(n)}</Choice>)}</div></fieldset>
        <div className={locked ? 'opacity-60' : ''}><label htmlFor="critic" className="mb-2 block text-sm font-medium">Toughest critic</label>
          <select id="critic" value={guess.critic ?? ''} onChange={e => set({ critic: e.target.value === '' ? null : Number(e.target.value) })}
            disabled={locked || !s.personas.length} className="min-h-11 w-full rounded-lg border border-zinc-300 bg-white px-3 text-sm sm:w-72">
            <option value="">{s.personas.length ? 'Pick a panelist' : 'Waiting for the panel…'}</option>
            {s.personas.map((p, i) => <option key={i} value={i}>{p.name}</option>)}
          </select></div>
        <fieldset disabled={locked} className="disabled:opacity-60"><legend className="mb-2 text-sm font-medium">Biggest complaint</legend>
          <div className="flex flex-wrap gap-2">{COMPLAINTS.filter(c => !s.spec?.is_free || c.id !== 'price').map(c => <Choice key={c.id} name="complaint" value={c.id} checked={guess.complaint === c.id} onChange={() => set({ complaint: c.id })}>{c.label}</Choice>)}</div></fieldset>
      </div>
    </Surface>
  )
}
