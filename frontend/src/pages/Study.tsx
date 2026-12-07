import { useEffect, useReducer, useState } from 'react'
import { useParams } from 'react-router-dom'
import { stayAwake, streamEvents } from '../api'
import Interview from '../components/Interview'
import CallTheRoom from '../components/live/CallTheRoom'
import Insights from '../components/live/Insights'
import LiveRoom from '../components/live/LiveRoom'
import Report from '../components/Report'
import Review from '../components/Review'
import Roles from '../components/Roles'
import Transcript from '../components/Transcript'
import { progressLabel } from '../liveRoom'
import { applyEvent, initialState } from '../studyState'

export default function StudyPage() {
  const id = Number(useParams().id)
  const [s, dispatch] = useReducer(applyEvent, initialState)
  const [streamError, setStreamError] = useState('')

  useEffect(() => {
    const ctrl = new AbortController()
    streamEvents(id, dispatch, ctrl.signal).catch(e => { if (!ctrl.signal.aborted) setStreamError(e.message) })
    return () => ctrl.abort()
  }, [id])

  useEffect(() => {
    if (s.ended) return
    const timer = setInterval(stayAwake, 5 * 60_000)
    return () => clearInterval(timer)
  }, [s.ended])

  const title = s.spec?.product_name ?? 'Setting up the study…'
  const progress = progressLabel(s)
  useEffect(() => { document.title = `${progress} · ${title} · Focus Groups Agents` }, [progress, title])

  const error = s.error || streamError
  const running = s.status === 'pending' || s.status === 'running'
  return (
    <div className="space-y-8">
      <header>
        <div className="flex items-baseline justify-between gap-4">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <span data-testid="status" className="text-sm text-zinc-500">{s.status} · ${s.cost.toFixed(2)}</span>
        </div>
        {s.spec && <p className="mt-1 max-w-[65ch] text-zinc-600">{s.spec.summary}</p>}
      </header>
      {error && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-rose-800">{error}</p>}

      {s.status === 'review' && s.spec ? <Review id={id} spec={s.spec} personas={s.personas} /> : running ? <LiveRoom id={id} s={s} /> : (
        <div className="space-y-8 print:hidden">
          <CallTheRoom id={id} s={s} />
          {s.highlights.length > 0 && <Insights s={s} />}
        </div>
      )}
      {s.report && <Report state={s} />}
      {s.status === 'done' && s.ended && <div className="print:hidden"><Interview studyId={id} personas={s.personas} initial={s.interviews} /></div>}
      <div className="space-y-3 print:hidden">{s.status !== 'review' && <Transcript s={s} />}<Roles /></div>
    </div>
  )
}
