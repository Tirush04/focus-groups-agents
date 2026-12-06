import { useEffect, useState } from 'react'
import type { Persona } from '../../api'
import type { StudyState } from '../../studyState'
import Waiting from '../Waiting'
import { waitingOn } from '../../liveRoom'
import { Avatar, Surface, btn, usePrefersReducedMotion } from './shared'

const tail = (text: string) => (text.length > 260 ? '…' + text.slice(-260) : text)

function Row({ k, v }: { k: string; v: string }) {
  return <div><dt className="text-xs font-medium text-zinc-500">{k}</dt><dd className="line-clamp-3 text-zinc-800">{v}</dd></div>
}

function Spotlight({ personas }: { personas: Persona[] }) {
  const [i, setI] = useState(0)
  const [paused, setPaused] = useState(false)
  const still = usePrefersReducedMotion()
  useEffect(() => {
    if (paused || still) return
    const timer = setInterval(() => setI(n => n + 1), 7000)
    return () => clearInterval(timer)
  }, [paused, still])
  const p = personas[((i % personas.length) + personas.length) % personas.length]
  return (
    <Surface label="Meet the panel">
      <div key={i} className="pop-in">
        <div className="flex items-center gap-3">
          <Avatar p={p} />
          <div><p className="font-medium">{p.name}, {p.age}</p><p className="text-sm text-zinc-500">{p.occupation} · {p.location}</p></div>
        </div>
        <dl className="mt-4 space-y-2 text-sm">
          <Row k="Background" v={p.background} /><Row k="Cares about" v={p.attitudes} /><Row k="Buys by" v={p.buying_behavior} />
        </dl>
      </div>
      <div className="mt-4 flex gap-2">
        <button className={btn} onClick={() => setI(n => n - 1)}>Previous</button>
        {!still && <button className={btn} onClick={() => setPaused(v => !v)}>{paused ? 'Play' : 'Pause'}</button>}
        <button className={btn} onClick={() => setI(n => n + 1)}>Next</button>
      </div>
    </Surface>
  )
}

/** Who is talking right now; between answers, the panelists' profiles; before the panel, what we will find out. */
export default function Speaker({ s }: { s: StudyState }) {
  const p = s.speaker !== null ? s.personas[s.speaker] : undefined
  const text = s.speaker !== null ? s.live[s.speaker] : undefined
  if (p && text !== undefined) {
    const asked = s.turns.findLast(t => t.kind === 'question')
    const others = Object.keys(s.live).length - 1
    return (
      <Surface label="Speaking now">
        <div className="flex items-center gap-3">
          <Avatar p={p} ring />
          <div><p className="font-medium">{p.name}, {p.age}</p><p className="text-sm text-zinc-500">{p.occupation} · {p.stance}</p></div>
        </div>
        <p className="mt-4 text-lg leading-snug text-zinc-800">{text ? tail(text) : <Waiting />}</p>
        {asked && <p className="mt-4 border-t border-zinc-100 pt-3 text-sm text-zinc-600"><b className="font-medium">Moderator asked:</b> {asked.text}{asked.why && <span className="mt-1 block text-zinc-500">Why this question: {asked.why}</span>}</p>}
        {others > 0 && <p className="mt-3 text-sm text-zinc-500">{others} more replying</p>}
      </Surface>
    )
  }
  const waiting = waitingOn(s)
  if (waiting) return (
    <Surface label={waiting === 'vote' ? 'The vote' : 'The moderator'}>
      <p className="text-lg leading-snug text-zinc-800">
        {waiting === 'vote' ? `Panelists are casting their final votes: ${s.polled} of ${s.panelSize} in.` : `Choosing the question for round ${s.round}, based on what has been said so far.`}
      </p>
      <p className="mt-3 text-sm text-zinc-500"><Waiting /></p>
    </Surface>
  )
  if (s.personas.length) return <Spotlight personas={s.personas} />
  return (
    <Surface label="Getting ready">
      {s.spec ? (
        <>
          <p className="font-medium">What we will find out</p>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-zinc-700">{s.spec.research_questions.map(q => <li key={q}>{q}</li>)}</ul>
        </>
      ) : (
        <div className="space-y-2" aria-hidden><div className="soft-pulse h-3 w-3/4 rounded bg-zinc-200" /><div className="soft-pulse h-3 w-1/2 rounded bg-zinc-200" /></div>
      )}
    </Surface>
  )
}
