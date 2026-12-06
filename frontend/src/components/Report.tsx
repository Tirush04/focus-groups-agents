import { memo, useDeferredValue, useMemo } from 'react'
import Markdown, { type Components } from 'react-markdown'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Persona, Quote, Score } from '../api'
import { intentBySegment, type StudyState } from '../studyState'

// Model output can be steered by an uploaded document: never auto-load remote images from it
// (a URL can smuggle report contents out), and open links in a new tab without an opener.
const markdownComponents: Components = {
  img: () => null,
  a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer noopener" className="underline">{children}</a>,
}

const Scores = memo(function Scores({ personas, scores, isFree }: { personas: Persona[]; scores: Score[]; isFree?: boolean }) {
  const bySegment = useMemo(() => intentBySegment(personas, scores), [personas, scores])
  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div>
        <h3 className="mb-2 text-sm font-medium text-zinc-600">{isFree ? 'Mean likelihood to use' : 'Mean purchase intent'} by segment (1–5)</h3>
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={bySegment}>
            <XAxis dataKey="segment" tick={{ fontSize: 12 }} interval={0}
              tickFormatter={(s: string) => (s.length > 18 ? `${s.slice(0, 17)}…` : s)} />
            <YAxis domain={[0, 5]} ticks={[1, 2, 3, 4, 5]} interval={0} width={24} />
            <Tooltip />
            <Bar dataKey="intent" fill="#3f3f46" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <table className="text-sm [&_td]:pr-4 [&_th]:pr-4">
        <thead><tr className="text-left text-zinc-500"><th>Panelist</th><th>{isFree ? 'Would use' : 'Intent'}</th><th>{isFree ? 'Would give' : 'Would pay'}</th></tr></thead>
        <tbody>
          {scores.map(sc => (
            <tr key={sc.persona} className="border-t border-zinc-100">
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

/** Plain code checked every quote; it only proves the words were said, so it shows by whom. */
function QuoteCheck({ quotes }: { quotes: Quote[] }) {
  const missing = quotes.filter(q => !q.said_by)
  return (
    <div data-testid="quote-check" className="rounded-lg bg-zinc-50 p-4 text-sm">
      <p className="font-medium">Quote check: {quotes.length - missing.length} of {quotes.length} found word for word in what panelists said</p>
      {missing.length > 0 && <><p className="mt-2 text-rose-800">Not found, so don't rely on {missing.length === 1 ? 'this' : 'these'}:</p>
        <ul className="mt-1 space-y-1 text-rose-800">{missing.map(q => <li key={q.quote}>“{q.quote}”</li>)}</ul></>}
      <details className="mt-2 print:hidden"><summary className="cursor-pointer text-zinc-600">Who said each quote</summary>
        <ul className="mt-2 space-y-1 text-zinc-600">{quotes.filter(q => q.said_by).map(q => <li key={q.quote}><b className="font-medium">{q.said_by}:</b> “{q.quote}”</li>)}</ul></details>
    </div>
  )
}

export default function Report({ state: s }: { state: StudyState }) {
  const report = useDeferredValue(s.report)  // keeps streaming smooth: re-parse only when idle
  return (
    <section className="space-y-6 rounded-2xl border border-zinc-200 bg-white p-6 shadow-soft">
      <div className="flex items-center justify-between gap-4">
        <h2 className="text-xl font-semibold tracking-tight">Report</h2>
        {s.status === 'done' && (
          <button onClick={() => window.print()} className="min-h-11 rounded-lg border border-zinc-300 bg-white px-4 text-sm font-medium transition-transform hover:bg-zinc-100 active:scale-[0.98] print:hidden">
            Download PDF
          </button>
        )}
      </div>
      {s.scores.length > 0 && <Scores personas={s.personas} scores={s.scores} isFree={s.spec?.is_free} />}
      {s.quotes.length > 0 && <QuoteCheck quotes={s.quotes} />}
      <article className="prose-sm max-w-none space-y-3 [&_h2]:mt-6 [&_h2]:text-base [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc">
        <Markdown components={markdownComponents}>{report}</Markdown>
      </article>
    </section>
  )
}
