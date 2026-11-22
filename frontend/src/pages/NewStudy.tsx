import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { createStudy, listStudies, type StudySummary } from '../api'

export default function NewStudy() {
  const navigate = useNavigate()
  const [studies, setStudies] = useState<StudySummary[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [listError, setListError] = useState('')

  useEffect(() => { listStudies().then(setStudies).catch(e => setListError(`Couldn't load past studies: ${e.message}`)) }, [])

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

  const field = 'mt-1 block w-full rounded-md border border-stone-300 bg-white px-3 py-2'
  return (
    <div className="grid gap-10 md:grid-cols-[2fr_1fr]">
      <form onSubmit={submit} className="space-y-5">
        <h1 className="text-2xl font-semibold">New focus group</h1>
        <label className="block">
          <span className="font-medium">What should the panel react to?</span>
          <textarea name="brief" required minLength={20} maxLength={20000} rows={8} className={field}
            placeholder="Product, ad or idea — what it is, who it's for, price, and what you want to learn." />
        </label>
        <div className="grid grid-cols-3 gap-4">
          <label className="block"><span className="font-medium">Panelists</span>
            <input name="panel_size" type="number" min={4} max={12} defaultValue={8} className={field} /></label>
          <label className="block"><span className="font-medium">Rounds</span>
            <input name="rounds" type="number" min={1} max={5} defaultValue={3} className={field} /></label>
          <label className="block"><span className="font-medium">PDF (optional)</span>
            <input name="pdf" type="file" accept="application/pdf" className="mt-2 block w-full text-sm" /></label>
        </div>
        {error && <p role="alert" className="text-red-700">{error}</p>}
        <button disabled={busy} className="rounded-md bg-stone-900 px-5 py-2.5 font-medium text-white disabled:opacity-50">
          {busy ? 'Starting…' : 'Run focus group'}
        </button>
        <p className="text-sm text-stone-500">Panelists are AI personas. Use the results to sharpen hypotheses, not as a substitute for real customers.</p>
      </form>
      <aside>
        <h2 className="mb-3 font-semibold">Past studies</h2>
        <ul className="space-y-2">
          {studies.map(s => (
            <li key={s.id}>
              <Link to={`/studies/${s.id}`} className="block rounded-md border border-stone-200 bg-white px-3 py-2 hover:border-stone-400">
                <div className="font-medium">{s.product_name ?? `Study #${s.id}`}</div>
                <div className="text-xs text-stone-500">{s.status} · ${s.cost_usd.toFixed(2)}</div>
              </Link>
            </li>
          ))}
          {!studies.length && <li className="text-sm text-stone-500">{listError || 'None yet.'}</li>}
        </ul>
      </aside>
    </div>
  )
}
