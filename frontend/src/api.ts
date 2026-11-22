export type Persona = {
  name: string; age: number; occupation: string; location: string; segment: string
  background: string; attitudes: string; buying_behavior: string
  stance: 'supporter' | 'neutral' | 'skeptic'; speaking_style: string
}
export type Spec = {
  product_name: string; summary: string; target_audience: string
  research_questions: string[]; segments: string[]
}
export type Turn = { round: number; persona: number | null; kind: 'question' | 'answer'; text: string }
export type Score = {
  persona: number; purchase_intent: number; willingness_to_pay: string
  top_driver: string; top_objection: string; quote: string
}
export type Status = 'pending' | 'running' | 'done' | 'failed'
export type StudySummary = { id: number; created_at: string; status: Status; cost_usd: number; product_name: string | null }
export type StudyDetail = {
  id: number; status: Status; error: string | null; cost_usd: number; report_md: string | null
  spec: Spec | null; personas: Persona[]; scores: Score[]
  turns: { round: number; persona_idx: number | null; kind: Turn['kind']; text: string }[]
  interviews: Record<string, { kind: string; text: string }[]>
}
export type StudyEvent = { type: string; [key: string]: unknown }

const authHeaders = (): Record<string, string> => {
  const token = localStorage.getItem('token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(path, { ...init, headers: { ...authHeaders(), ...init.headers } })
  if (res.status === 401) {
    const token = window.prompt('This server needs an access token:')
    if (token) {
      localStorage.setItem('token', token)
      return request(path, init)
    }
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    const detail = Array.isArray(body.detail) ? body.detail.map((d: { msg: string }) => d.msg).join('; ') : body.detail
    throw new Error(detail || `Request failed (${res.status})`)
  }
  return res
}

export const createStudy = async (form: FormData): Promise<number> =>
  (await (await request('/api/studies', { method: 'POST', body: form })).json()).id

export const listStudies = async (): Promise<StudySummary[]> => (await request('/api/studies')).json()

/** Parses a text/event-stream body; returns the events contained in complete frames plus the leftover. */
export function parseSSE(buffer: string): { events: StudyEvent[]; rest: string } {
  const frames = buffer.replace(/\r\n/g, '\n').split('\n\n')
  const rest = frames.pop() ?? ''
  const events = frames.flatMap(frame => {
    const data = frame.split('\n').filter(l => l.startsWith('data:')).map(l => l.slice(5).trimStart()).join('\n')
    return data ? [JSON.parse(data) as StudyEvent] : []
  })
  return { events, rest }
}

/** fetch-based SSE (unlike EventSource it can send the auth header). */
export async function streamEvents(id: number, onEvent: (e: StudyEvent) => void, signal: AbortSignal) {
  const res = await request(`/api/studies/${id}/events`, { signal })
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    const parsed = parseSSE(buffer + value)
    buffer = parsed.rest
    parsed.events.forEach(onEvent)
  }
}

export async function chat(id: number, idx: number, message: string, onChunk: (t: string) => void) {
  const res = await request(`/api/studies/${id}/personas/${idx}/chat`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message }),
  })
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader()
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    onChunk(value)
  }
}
