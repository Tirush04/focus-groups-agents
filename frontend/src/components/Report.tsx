import Markdown from 'react-markdown'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { intentBySegment, type StudyState } from '../studyState'

export default function Report({ state: s }: { state: StudyState }) {
  const bySegment = intentBySegment(s.personas, s.scores)
  return (
    <section className="space-y-6 rounded-lg border border-stone-200 bg-white p-6">
      <h2 className="text-lg font-semibold">Report</h2>
      {s.scores.length > 0 && (
        <div className="grid gap-6 md:grid-cols-2">
          <div>
            <h3 className="mb-2 text-sm font-medium text-stone-600">Mean purchase intent by segment (1–5)</h3>
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={bySegment}>
                <XAxis dataKey="segment" tick={{ fontSize: 12 }} />
                <YAxis domain={[0, 5]} ticks={[1, 2, 3, 4, 5]} width={24} />
                <Tooltip />
                <Bar dataKey="intent" fill="#57534e" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <table className="text-sm">
            <thead><tr className="text-left text-stone-500"><th>Panelist</th><th>Intent</th><th>Would pay</th></tr></thead>
            <tbody>
              {s.scores.map(sc => (
                <tr key={sc.persona} className="border-t border-stone-100">
                  <td className="py-1">{s.personas[sc.persona]?.name}</td>
                  <td>{sc.purchase_intent}/5</td>
                  <td>{sc.willingness_to_pay}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <article className="prose-sm max-w-none space-y-3 [&_h2]:mt-6 [&_h2]:text-base [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc">
        <Markdown>{s.report}</Markdown>
      </article>
    </section>
  )
}
