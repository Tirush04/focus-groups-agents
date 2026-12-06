import type { StudyState } from '../../studyState'
import CallTheRoom from './CallTheRoom'
import Insights from './Insights'
import Progress from './Progress'
import Seats from './Seats'
import Speaker from './Speaker'

/** What you watch while the study runs: progress, who is talking, what they say, and a game. */
export default function LiveRoom({ id, s }: { id: number; s: StudyState }) {
  return (
    <div className="space-y-6">
      <Progress s={s} />
      {/* One column on a phone (board before game); on desktop the board spans both left-hand blocks. */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-start">
        <div className="space-y-5 lg:col-start-1 lg:row-start-1"><Seats s={s} /><Speaker s={s} /></div>
        <div className="lg:col-start-2 lg:row-span-2 lg:row-start-1"><Insights s={s} /></div>
        <div className="lg:col-start-1 lg:row-start-2"><CallTheRoom id={id} s={s} /></div>
      </div>
    </div>
  )
}
