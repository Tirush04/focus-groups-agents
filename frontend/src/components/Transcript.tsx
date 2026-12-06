import { splitByHighlights } from '../liveRoom'
import type { StudyState } from '../studyState'
import { PanelCards } from './live/Seats'
import Waiting from './Waiting'

const KIND_LABEL = { good: 'Good point', bad: 'Worry', idea: 'Idea' }

/** The full discussion, with the words behind each highlight marked. Folded away by default. */
export default function Transcript({ s }: { s: StudyState }) {
  const name = (i: number | null) => (i === null ? 'Moderator' : s.personas[i]?.name ?? `#${i}`)
  const answers = s.turns.filter(t => t.kind === 'answer').length
  const fold = 'group rounded-2xl border border-zinc-200 bg-white px-5'
  const summary = 'flex min-h-11 cursor-pointer items-center text-sm font-medium'
  return (
    <div className="space-y-3">
      {s.personas.length > 0 && (
        <details className={fold}><summary className={summary}>The panel ({s.personas.length})</summary><PanelCards personas={s.personas} /></details>
      )}
      {(answers > 0 || Object.keys(s.live).length > 0) && (
        <details className={fold}>
          <summary className={summary}>Full transcript ({answers} answers)</summary>
          <div className="space-y-3 pb-4 pt-2">
            {s.turns.map((t, i) => t.kind === 'question'
              ? <p key={i} className="pt-3 font-medium text-zinc-800">Round {t.round} · Moderator: {t.text}{t.why && <span className="mt-1 block text-sm font-normal text-zinc-500">Why this question: {t.why}</span>}</p>
              : (
                <p key={i} className="rounded-lg bg-zinc-50 p-3"><b>{name(t.persona)}:</b>{' '}
                  {splitByHighlights(t.text, t.persona as number, s.highlights).map((part, j) => part.kind
                    ? <mark key={j} className={`hl-${part.kind}`} title={KIND_LABEL[part.kind]}>{part.text}</mark>
                    : part.text)}
                </p>
              ))}
            {Object.entries(s.live).map(([p, text]) => (
              <p key={`live-${p}`} className="rounded-lg bg-zinc-50 p-3 text-zinc-500"><b>{name(+p)}:</b> {text || <Waiting />}</p>
            ))}
          </div>
        </details>
      )}
    </div>
  )
}
