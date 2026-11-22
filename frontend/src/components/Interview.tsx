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
    <section className="space-y-4 rounded-lg border border-stone-200 bg-white p-6">
      <h2 className="text-lg font-semibold">Interview a panelist</h2>
      <div className="flex flex-wrap gap-2">
        {personas.map((p, i) => (
          <button key={p.name} onClick={() => setIdx(i)}
            className={`rounded-full px-3 py-1 text-sm ${i === idx ? 'bg-stone-900 text-white' : 'bg-stone-100'}`}>{p.name}</button>
        ))}
      </div>
      <div className="space-y-2">
        {thread.map((m, i) => (
          <p key={i} className={m.kind === 'interview_q' ? 'text-right text-stone-600' : 'rounded-md bg-stone-50 p-3'}>
            {m.kind === 'interview_a' && <b>{personas[idx]?.name}: </b>}{m.text || '…'}
          </p>
        ))}
      </div>
      <form onSubmit={send} className="flex gap-2">
        <input name="message" maxLength={2000} placeholder={`Ask ${personas[idx]?.name ?? ''} a follow-up…`}
          className="flex-1 rounded-md border border-stone-300 px-3 py-2" />
        <button disabled={busy} className="rounded-md bg-stone-900 px-4 py-2 text-white disabled:opacity-50">Ask</button>
      </form>
    </section>
  )
}
