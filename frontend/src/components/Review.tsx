import { useState, type FormEvent } from 'react'
import { approveStudy, type Persona, type Spec } from '../api'
import { Surface, btn } from './live/shared'

const MIN_PANEL = 4
const field = 'mt-1 block min-h-11 w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm'
const DETAILS: [keyof Persona, string][] = [
  ['name', 'Name'], ['occupation', 'Occupation'], ['location', 'Location'], ['segment', 'Customer group'],
  ['background', 'Background'], ['attitudes', 'Cares about'], ['buying_behavior', 'Buys by'], ['speaking_style', 'Way of speaking'],
]

/** The review gate: nothing is discussed until a person has approved or edited the plan and the panel. */
export default function Review({ id, spec, personas }: { id: number; spec: Spec; personas: Persona[] }) {
  const [summary, setSummary] = useState(spec.summary)
  const [questions, setQuestions] = useState(spec.research_questions.join('\n'))
  const [isFree, setIsFree] = useState(!!spec.is_free)
  const [panel, setPanel] = useState(() => personas.map((p, key) => ({ ...p, key })))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const edit = (key: number, change: Partial<Persona>) => setPanel(ps => ps.map(p => (p.key === key ? { ...p, ...change } : p)))

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await approveStudy(id, {
        summary, is_free: isFree, research_questions: questions.split('\n').map(q => q.trim()).filter(Boolean),
        personas: panel.map(({ key: _key, ...p }) => p),
      })
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <Surface label="Your review">
        <h2 className="text-lg font-semibold tracking-tight">Check the plan before anyone speaks</h2>
        <p className="mt-1 max-w-[65ch] text-sm text-zinc-600">The AI wrote this from your brief. Fix anything it got wrong or made up. The discussion starts when you approve it.</p>
        <div className="mt-5 space-y-5">
          <label className="block text-sm font-medium">What panelists are told
            <textarea required maxLength={2000} rows={3} value={summary} onChange={e => setSummary(e.target.value)} className={`${field} font-normal`} /></label>
          <label className="block text-sm font-medium">What the moderator should find out (one per line)
            <textarea required rows={5} value={questions} onChange={e => setQuestions(e.target.value)} className={`${field} font-normal`} /></label>
          <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="size-5" checked={isFree} onChange={e => setIsFree(e.target.checked)} />
            It's free to use, so ask how likely people are to use it instead of buy it</label>
        </div>
      </Surface>
      <Surface label={`The panel (${panel.length})`}>
        <ul className="divide-y divide-zinc-200">
          {panel.map(p => (
            <li key={p.key} className="flex items-start justify-between gap-4 py-3">
              <details className="min-w-0 flex-1">
                <summary className="cursor-pointer text-sm"><b className="font-medium">{p.name}, {p.age}</b> <span className="text-zinc-500">· {p.occupation} · {p.segment} · {p.stance}</span></summary>
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  {DETAILS.map(([k, label]) => (
                    <label key={k} className="block text-xs font-medium text-zinc-500">{label}
                      <textarea required={k === 'name'} maxLength={2000} rows={2} value={p[k]} onChange={e => edit(p.key, { [k]: e.target.value })} className={`${field} text-zinc-900`} /></label>
                  ))}
                  <label className="block text-xs font-medium text-zinc-500">Starting view
                    <select value={p.stance} onChange={e => edit(p.key, { stance: e.target.value as Persona['stance'] })} className={`${field} text-zinc-900`}>
                      <option>supporter</option><option>neutral</option><option>skeptic</option>
                    </select></label>
                </div>
              </details>
              <button type="button" className={btn} aria-label={`Remove ${p.name}`} disabled={panel.length <= MIN_PANEL}
                onClick={() => setPanel(ps => ps.filter(x => x.key !== p.key))}>Remove</button>
            </li>
          ))}
        </ul>
        {panel.length <= MIN_PANEL && <p className="mt-2 text-sm text-zinc-500">A panel needs at least {MIN_PANEL} people.</p>}
      </Surface>
      {error && <p role="alert" className="text-rose-800">{error}</p>}
      <button disabled={busy} className="min-h-11 rounded-lg bg-zinc-900 px-6 font-medium text-white transition-transform hover:bg-zinc-800 active:scale-[0.98] disabled:opacity-50">
        {busy ? 'Starting…' : 'Approve and start discussion'}
      </button>
    </form>
  )
}
