import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { checkKey, clearKey, loadKey, readKey, saveKey, type Provider } from '../api'
import { btn } from '../components/live/shared'

const PROVIDERS: Record<Provider, { label: string; cost: string; url: string }> = {
  gemini: { label: 'Google Gemini', cost: 'Free. Google may use what you type to improve its products.', url: 'https://aistudio.google.com/api-keys' },
  groq: { label: 'Groq (GPT and Qwen models)', cost: "Free. Slower than Gemini, about five studies a day, and it can't read PDFs.", url: 'https://console.groq.com/keys' },
  openai: { label: 'ChatGPT (OpenAI)', cost: 'Not free: OpenAI needs at least $5 of API credit, and a ChatGPT subscription may not include any. We estimate a few cents a study.', url: 'https://platform.openai.com/api-keys' },
}
const field = 'mt-1.5 block min-h-11 w-full rounded-lg border border-zinc-300 bg-white px-3 py-2.5'

export default function ApiKey() {
  const navigate = useNavigate()
  const [saved, setSaved] = useState(loadKey)
  const [provider, setProvider] = useState<Provider>(saved?.provider ?? 'gemini')
  const [key, setKey] = useState('')
  const [remember, setRemember] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const p = PROVIDERS[provider]

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const entry = readKey(key, provider)
      await checkKey(entry)
      saveKey(entry, remember)
      navigate('/')
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="max-w-xl space-y-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Use your own API key</h1>
        <p className="mt-2 text-zinc-600">An API key lets this app use an AI model on your account.</p>
      </div>
      {saved && (
        <div className="flex items-center justify-between gap-4 rounded-lg border border-zinc-200 bg-white p-4 text-sm">
          <span>Using your {PROVIDERS[saved.provider].label} key ending in {saved.key.slice(-4)}.</span>
          <button type="button" className={btn} onClick={() => { clearKey(); setSaved(null) }}>Remove key</button>
        </div>
      )}
      <label className="block"><span className="font-medium">AI provider</span>
        <select value={provider} onChange={e => setProvider(e.target.value as Provider)} className={field}>
          {Object.entries(PROVIDERS).map(([id, x]) => <option key={id} value={id}>{x.label}</option>)}
        </select></label>
      <p className="text-sm text-zinc-600">{p.cost} <a href={p.url} target="_blank" rel="noreferrer noopener" className="font-medium underline underline-offset-4">Get a key</a></p>
      <label className="block"><span className="font-medium">API key</span>
        <input type="password" required autoComplete="off" spellCheck={false} value={key} onChange={e => setKey(e.target.value)} className={field} /></label>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="size-5" checked={remember} onChange={e => setRemember(e.target.checked)} />
        Remember it on this computer (leave off on a shared one)</label>
      {error && <p role="alert" className="text-rose-800">{error}</p>}
      <button disabled={busy} className="min-h-11 rounded-lg bg-zinc-900 px-6 font-medium text-white transition-transform hover:bg-zinc-800 active:scale-[0.98] disabled:opacity-50">{busy ? 'Checking…' : 'Check and save'}</button>
      <p className="text-sm text-zinc-500">Your key is kept in this browser. It passes through our server to run your studies and interviews, and is never saved there.</p>
    </form>
  )
}
