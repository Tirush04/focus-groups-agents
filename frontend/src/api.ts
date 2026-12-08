export type Persona = {
  name: string; age: number; occupation: string; location: string; segment: string
  background: string; attitudes: string; buying_behavior: string
  stance: 'supporter' | 'neutral' | 'skeptic'; speaking_style: string
}
export type Spec = {
  product_name: string; summary: string; target_audience: string
  research_questions: string[]; segments: string[]
  is_free?: boolean  // missing on older studies
}
export type Turn = { round: number; persona: number | null; kind: 'question' | 'answer'; text: string; why?: string }
export type ObjectionType = 'price' | 'trust' | 'no_need' | 'hassle' | 'other'
export type Score = {
  persona: number; purchase_intent: number; willingness_to_pay: string
  top_driver: string; top_objection: string; quote: string
  objection_type?: ObjectionType  // missing on studies made before the live room
}
/** A point worth a founder's attention; `quote` is the exact words the panelist said. */
export type Highlight = { persona: number; round: number; kind: 'good' | 'bad' | 'idea'; label: string; quote: string }
export type Phase = 'brief' | 'panel' | 'reactions' | 'rounds' | 'vote' | 'report' | 'done'
export type Status = 'pending' | 'running' | 'review' | 'done' | 'failed'
export type StudySummary = { id: number; created_at: string; status: Status; cost_usd: number; product_name: string | null }
export type StudyDetail = {
  id: number; status: Status; error: string | null; cost_usd: number; report_md: string | null
  panel_size: number; rounds: number; created_at: string
  spec: Spec | null; personas: Persona[]; scores: Score[]; turns: Turn[]; highlights: Highlight[]
  interviews: Record<string, { kind: string; text: string }[]>; quotes: Quote[]
}
/** A quote in the report and who said it word for word; null = nobody did. */
export type Quote = { quote: string; said_by: string | null }
export type StudyEvent = { type: string; [key: string]: unknown }

// ---- The visitor's own model key. It stays in this browser and goes to our server only with requests that need it.
export type Provider = 'gemini' | 'groq' | 'openai'
export type ModelKey = { provider: Provider; key: string }
export function loadKey(): ModelKey | null {
  try {
    const k: ModelKey | null = JSON.parse(sessionStorage.getItem('model-key') ?? localStorage.getItem('model-key') ?? 'null')
    return k && ['gemini', 'groq', 'openai'].includes(k.provider) ? k : null  // others were offered once
  } catch { return null }
}
/** What someone meant to paste: no stray spaces, quotes or NAME= in front, and the provider the key itself shows. */
export function readKey(pasted: string, chosen: Provider): ModelKey {
  const key = pasted.replace(/[\s"'`\u201c\u201d\u2018\u2019\u200b-\u200d\ufeff]/g, '').replace(/^\w+=/, '')
  if (key.startsWith('sk-ant-')) throw new Error("That's a Claude key. Use a Google Gemini, Groq or ChatGPT key.")
  if (!/^[A-Za-z0-9_.-]{10,500}$/.test(key)) throw new Error("That doesn't look like an API key. Copy it again from the provider's page.")
  return { key, provider: key.startsWith('sk-') ? 'openai' : key.startsWith('gsk_') ? 'groq' : /^(AIza|AQ\.)/.test(key) ? 'gemini' : chosen }
}
export function clearKey() { sessionStorage.removeItem('model-key'); localStorage.removeItem('model-key') }
export function saveKey(k: ModelKey, remember: boolean) {
  clearKey()
  ;(remember ? localStorage : sessionStorage).setItem('model-key', JSON.stringify(k))
}
const keyHeaders = (k = loadKey()): Record<string, string> => (k ? { 'X-LLM-Provider': k.provider, 'X-LLM-Key': k.key } : {})
export const checkKey = (k: ModelKey) => request('/api/key/check', { method: 'POST', headers: keyHeaders(k) })
export const needsKey = async (): Promise<boolean> => !loadKey() && (await getConfig()).needs_key

/** A random id for this browser, so on a shared server people see only their own studies. */
function visitorId(): string {
  const saved = localStorage.getItem('visitor')
  if (saved) return saved
  const id = Array.from(crypto.getRandomValues(new Uint8Array(24)), b => b.toString(16).padStart(2, '0')).join('')
  localStorage.setItem('visitor', id)
  return id
}

const authHeaders = (): Record<string, string> => {
  const token = localStorage.getItem('token')
  return { 'X-Visitor': visitorId(), ...(token && { Authorization: `Bearer ${token}` }) }
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(path, { ...init, headers: { ...authHeaders(), ...init.headers } })
  if (res.status === 401 && (await res.clone().json().catch(() => ({}))).detail === 'Sign in first') {
    window.dispatchEvent(new Event(SIGNED_OUT))
  } else if (res.status === 401) {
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

/** Fired when the server says nobody is signed in (any more). */
export const SIGNED_OUT = 'signed-out'
export type Me = { email: string; name: string; wants_email: boolean; is_admin: boolean }
/** A google_client_id means a public site, where people sign in. */
export type Config = { needs_key: boolean; google_client_id: string; contact_email: string; user: Me | null }
export type AppUser = Omit<Me, 'is_admin'> & { created_at: number; last_seen: number; visits: number; studies: number }
const send = (method: string, path: string, body: object) =>
  request(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const getConfig = async (): Promise<Config> => (await request('/api/config')).json()
export const signIn = (credential: string, wants_email: boolean) => send('POST', '/api/signin', { credential, wants_email })
export const signOut = () => request('/api/signout', { method: 'POST' })
export const setWantsEmail = (wants_email: boolean) => send('PATCH', '/api/me', { wants_email })
export const deleteAccount = () => request('/api/me', { method: 'DELETE' })
export const listUsers = async (): Promise<AppUser[]> => (await request('/api/admin/users')).json()

/** Free hosts switch a site off when nobody calls it, which would end a study that is still going. */
export const stayAwake = () => fetch('/api/health').catch(() => {})

export const createStudy = async (form: FormData): Promise<number> =>
  (await (await request('/api/studies', { method: 'POST', body: form, headers: keyHeaders() })).json()).id

export const approveStudy = (id: number, review: Pick<Spec, 'summary' | 'research_questions'> & { is_free: boolean; personas: Persona[] }) =>
  request(`/api/studies/${id}/approve`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(review) })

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

async function readText(res: Response, onChunk: (text: string) => void) {
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader()
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    onChunk(value)
  }
}

/** fetch-based SSE (unlike EventSource it can send the auth header). */
export async function streamEvents(id: number, onEvent: (e: StudyEvent) => void, signal: AbortSignal) {
  let buffer = ''
  await readText(await request(`/api/studies/${id}/events`, { signal }), chunk => {
    const parsed = parseSSE(buffer + chunk)
    buffer = parsed.rest
    parsed.events.forEach(onEvent)
  })
}

export async function chat(id: number, idx: number, message: string, onChunk: (t: string) => void) {
  await readText(await request(`/api/studies/${id}/personas/${idx}/chat`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', ...keyHeaders() }, body: JSON.stringify({ message }),
  }), onChunk)
}
