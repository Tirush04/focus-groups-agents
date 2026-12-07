import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { createStudy, listStudies, needsKey, type StudySummary } from '../api'

const EXAMPLE = 'A reusable water bottle with a built-in filter for college students, $35. We want to learn whether students would switch from bottled water, what would make them trust the filter, and what would stop them from buying.'
const field = 'mt-1.5 block min-h-11 w-full rounded-lg border border-zinc-300 bg-white px-3 py-2.5 transition-colors hover:border-zinc-400'

export default function NewStudy() {
  const navigate = useNavigate()
  const brief = useRef<HTMLTextAreaElement>(null)
  const [studies, setStudies] = useState<StudySummary[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [keyMissing, setKeyMissing] = useState(false)
  const [listError, setListError] = useState('')

  useEffect(() => { listStudies().then(setStudies).catch(e => setListError(`Couldn't load past studies: ${e.message}`)) }, [])

  useEffect(() => { needsKey().then(setKeyMissing).catch(() => {}) }, [])

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    if (!(form.get('pdf') as File | null)?.size) form.delete('pdf')
    setBusy(true)
    setError('')
    try {
      navigate(`/studies/${await createStudy(form)}`)
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="grid gap-12 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <form onSubmit={submit} className="space-y-6">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Test an idea on a panel</h1>
          <p className="mt-2 max-w-[60ch] text-zinc-600">Describe your product, ad or idea. A panel of AI personas reacts while you watch, then you get a report and can interview anyone on it.</p>
        </div>
        {keyMissing && <p className="rounded-lg border border-zinc-300 bg-white p-4 text-sm">To run a study, first <Link to="/key" className="font-medium underline underline-offset-4">add your API key</Link>. A Gemini key is free and takes about a minute.</p>}
        <label className="block">
          <span className="font-medium">What should the panel react to?</span>
          <textarea ref={brief} name="brief" required minLength={20} maxLength={20000} rows={7} className={field}
            placeholder="What it is, who it's for, the price, and what you want to learn." />
        </label>
        <p className="-mt-3 max-w-[60ch] text-sm text-zinc-500">Don't enter confidential or personal information. On the free plan, Google may use what you type to improve its products.</p>
        <button type="button" className="-mt-2 inline-flex min-h-11 items-center text-sm font-medium text-zinc-600 underline underline-offset-4 hover:text-zinc-900"
          onClick={() => { if (brief.current) brief.current.value = EXAMPLE }}>Use an example</button>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <label className="block"><span className="font-medium">Panelists</span>
            <input name="panel_size" type="number" min={4} max={12} defaultValue={8} className={field} /></label>
          <label className="block"><span className="font-medium">Rounds</span>
            <input name="rounds" type="number" min={1} max={5} defaultValue={3} className={field} /></label>
          <label className="col-span-2 block sm:col-span-1"><span className="font-medium">Upload your idea as a PDF (optional)</span>
            <input name="pdf" type="file" accept="application/pdf" className="mt-3 block w-full text-sm" /></label>
        </div>
        {error && <p role="alert" className="text-rose-800">{error}</p>}
        <button disabled={busy || keyMissing} className="min-h-11 rounded-lg bg-zinc-900 px-6 font-medium text-white transition-transform hover:bg-zinc-800 active:scale-[0.98] disabled:opacity-50">
          {busy ? 'Starting…' : 'Run focus group'}
        </button>
        <p className="max-w-[60ch] text-sm text-zinc-500">Panelists are AI personas. Use the results to sharpen hypotheses, not as a substitute for real customers.</p>
      </form>
      <aside>
        <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-zinc-500">Past studies</h2>
        <ul className="divide-y divide-zinc-200 border-y border-zinc-200">
          {studies.map(s => (
            <li key={s.id}>
              <Link to={`/studies/${s.id}`} className="flex min-h-11 items-baseline justify-between gap-3 py-3 transition-colors hover:text-zinc-600">
                <span className="font-medium">{s.product_name ?? `Study #${s.id}`}</span>
                <span className="text-xs text-zinc-500">{s.status}</span>
              </Link>
            </li>
          ))}
          {!studies.length && <li className="py-3 text-sm text-zinc-500">{listError || 'None yet. Your studies will be saved here.'}</li>}
        </ul>
      </aside>
    </div>
  )
}
