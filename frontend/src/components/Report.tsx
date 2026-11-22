import { memo, useDeferredValue, useMemo } from 'react'
import Markdown, { type Components } from 'react-markdown'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Persona, Score } from '../api'
import { intentBySegment, type StudyState } from '../studyState'

// Model output can be steered by an uploaded document: never auto-load remote images from it
// (a URL can smuggle report contents out), and open links in a new tab without an opener.
const markdownComponents: Components = {
  img: () => null,
  a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer noopener" className="underline">{children}</a>,
}

const Scores = memo(function Scores({ personas, scores }: { personas: Persona[]; scores: Score[] }) {
  const bySegment = useMemo(() => intentBySegment(personas, scores), [personas, scores])
  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div>
        <h3 className="mb-2 text-sm font-medium text-stone-600">Mean purchase intent by segment (1–5)</h3>
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={bySegment}>
            <XAxis dataKey="segment" tick={{ fontSize: 12 }} interval={0}
              tickFormatter={(s: string) => (s.length > 18 ? `${s.slice(0, 17)}…` : s)} />
            <YAxis domain={[0, 5]} ticks={[1, 2, 3, 4, 5]} width={24} />
            <Tooltip />
            <Bar dataKey="intent" fill="#57534e" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <table className="text-sm [&_td]:pr-4 [&_th]:pr-4">
        <thead><tr className="text-left text-stone-500"><th>Panelist</th><th>Intent</th><th>Would pay</th></tr></thead>
        <tbody>
          {scores.map(sc => (
            <tr key={sc.persona} className="border-t border-stone-100">
              <td className="py-1">{personas[sc.persona]?.name}</td>
              <td>{sc.purchase_intent}/5</td>
              <td>{sc.willingness_to_pay}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
})

export default function Report({ state: s }: { state: StudyState }) {
  const report = useDeferredValue(s.report)  // keeps streaming smooth: re-parse only when idle
  return (
    <section className="space-y-6 rounded-lg border border-stone-200 bg-white p-6">
      <h2 className="text-lg font-semibold">Report</h2>
      {s.scores.length > 0 && <Scores personas={s.personas} scores={s.scores} />}
      <article className="prose-sm max-w-none space-y-3 [&_h2]:mt-6 [&_h2]:text-base [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc">
        <Markdown components={markdownComponents}>{report}</Markdown>
      </article>
    </section>
  )
}
