import { useEffect, useState } from 'react'
import { STEPS, progressLabel, stepStates } from '../../liveRoom'
import type { StudyState } from '../../studyState'

function Elapsed({ since }: { since: number | null }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const sec = since ? Math.max(0, Math.floor((now - since) / 1000)) : 0
  return <span className="text-sm tabular-nums text-zinc-500">{Math.floor(sec / 60)}:{String(sec % 60).padStart(2, '0')}</span>
}

export default function Progress({ s }: { s: StudyState }) {
  return (
    <div>
      <div className="flex items-baseline justify-between gap-4">
        <p className="font-medium" role="status" aria-label={STEPS.find(x => x.id === s.phase)?.label}>{progressLabel(s)}</p>
        <Elapsed since={s.startedMs} />
      </div>
      <ol aria-label="Progress" className="mt-3 grid grid-cols-6 gap-1.5">
        {stepStates(s).map(step => (
          <li key={step.id} className="min-w-0" aria-current={step.state === 'active' ? 'step' : undefined}>
            <div className={`h-1 rounded-full ${step.state === 'todo' ? 'bg-zinc-200' : 'bg-zinc-900'} ${step.state === 'active' ? 'soft-pulse' : ''}`} />
            <span aria-hidden className={`mt-1.5 hidden truncate text-xs sm:block ${step.state === 'todo' ? 'text-zinc-400' : 'text-zinc-700'}`}>{step.label}</span>
            <span className="sr-only">{step.label}, {step.state === 'done' ? 'done' : step.state === 'active' ? 'in progress' : 'waiting'}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}
