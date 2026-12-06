import { useState, type FormEvent } from 'react'
import { chat, type Persona, type StudyDetail } from '../api'

type Message = { kind: string; text: string }

export default function Interview({ studyId, personas, initial }:
  { studyId: number; personas: Persona[]; initial: StudyDetail['interviews'] }) {
  const [idx, setIdx] = useState(0)
  const [threads, setThreads] = useState<Record<string, Message[]>>(initial)
  const [busy, setBusy] = useState(false)
  const thread = threads[idx] ?? []

  const append = (i: number, update: (t: Message[]) => Message[]) =>
    setThreads(prev => ({ ...prev, [i]: update(prev[i] ?? []) }))

  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const input = e.currentTarget.elements.namedItem('message') as HTMLInputElement
    const message = input.value.trim()
    if (!message) return
    const target = idx
    input.value = ''
    setBusy(true)
    append(target, t => [...t, { kind: 'interview_q', text: message }, { kind: 'interview_a', text: '' }])
    try {
      await chat(studyId, target, message, chunk =>
        append(target, t => [...t.slice(0, -1), { kind: 'interview_a', text: t[t.length - 1].text + chunk }]))
    } catch (err) {
      append(target, t => [...t.slice(0, -1), { kind: 'interview_a', text: `[${(err as Error).message}]` }])
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="space-y-4 rounded-2xl border border-zinc-200 bg-white p-6 shadow-soft">
      <h2 className="text-xl font-semibold tracking-tight">Interview a panelist</h2>
      <div className="flex flex-wrap gap-2">
        {personas.map((p, i) => (
          <button key={p.name} onClick={() => setIdx(i)}
            aria-pressed={i === idx} className={`min-h-11 rounded-full px-4 text-sm transition-transform active:scale-[0.98] ${i === idx ? 'bg-zinc-900 text-white' : 'bg-zinc-100 hover:bg-zinc-200'}`}>{p.name}</button>
        ))}
      </div>
      <div className="space-y-2">
        {thread.map((m, i) => (
          <p key={i} className={m.kind === 'interview_q' ? 'text-right text-zinc-600' : 'rounded-lg bg-zinc-50 p-3'}>
            {m.kind === 'interview_a' && <b>{personas[idx]?.name}: </b>}{m.text || '…'}
          </p>
        ))}
      </div>
      <form onSubmit={send} className="flex gap-2">
        <input name="message" maxLength={2000} placeholder={`Ask ${personas[idx]?.name ?? ''} a follow-up…`}
          className="min-h-11 min-w-0 flex-1 rounded-lg border border-zinc-300 px-3" />
        <button disabled={busy} className="min-h-11 rounded-lg bg-zinc-900 px-5 font-medium text-white transition-transform hover:bg-zinc-800 active:scale-[0.98] disabled:opacity-50">Ask</button>
      </form>
    </section>
  )
}
