import { useEffect, useReducer, useState } from 'react'
import { useParams } from 'react-router-dom'
import { streamEvents } from '../api'
import Interview from '../components/Interview'
import Report from '../components/Report'
import Waiting from '../components/Waiting'
import { applyEvent, initialState } from '../studyState'

const stanceColor = { supporter: 'bg-emerald-100 text-emerald-800', neutral: 'bg-stone-200 text-stone-700', skeptic: 'bg-amber-100 text-amber-800' }

export default function StudyPage() {
  const id = Number(useParams().id)
  const [s, dispatch] = useReducer(applyEvent, initialState)
  const [streamError, setStreamError] = useState('')

  useEffect(() => {
    const ctrl = new AbortController()
    streamEvents(id, dispatch, ctrl.signal).catch(e => { if (!ctrl.signal.aborted) setStreamError(e.message) })
    return () => ctrl.abort()
  }, [id])

  const error = s.error || streamError
  const name = (i: number | null) => (i === null ? 'Moderator' : s.personas[i]?.name ?? `#${i}`)
  return (
    <div className="space-y-8">
      <div className="flex items-baseline justify-between">
        <h1 className="text-2xl font-semibold">{s.spec?.product_name ?? 'Setting up the study…'}</h1>
        <span data-testid="status" className="text-sm text-stone-500">{s.status} · ${s.cost.toFixed(2)}</span>
      </div>
      {error && <p role="alert" className="rounded-md bg-red-50 p-3 text-red-800">{error}</p>}
      {s.spec && <p className="text-stone-600">{s.spec.summary}</p>}

      {s.personas.length > 0 && (
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {s.personas.map(p => (
            <div key={p.name} className="rounded-lg border border-stone-200 bg-white p-3 text-sm">
              <div className="font-medium">{p.name}, {p.age}</div>
              <div className="text-stone-500">{p.occupation} · {p.location}</div>
              <span className={`mt-2 inline-block rounded px-2 py-0.5 text-xs ${stanceColor[p.stance]}`}>{p.segment} · {p.stance}</span>
            </div>
          ))}
        </section>
      )}

      {(s.turns.length > 0 || Object.keys(s.live).length > 0) && (
        <section className="space-y-3">
          <h2 className="text-lg font-semibold">Discussion</h2>
          {s.turns.map((t, i) => t.kind === 'question'
            ? <p key={i} className="pt-3 font-medium text-stone-800">Round {t.round} · Moderator: {t.text}</p>
            : <p key={i} className="rounded-md bg-white p-3"><b>{name(t.persona)}:</b> {t.text}</p>)}
          {Object.entries(s.live).map(([p, text]) => (
            <p key={`live-${p}`} className="rounded-md bg-white p-3 text-stone-500"><b>{name(+p)}:</b> {text || <Waiting />}</p>
          ))}
        </section>
      )}

      {s.report && <Report state={s} />}
      {s.status === 'done' && s.ended && <Interview studyId={id} personas={s.personas} initial={s.interviews} />}
    </div>
  )
}
