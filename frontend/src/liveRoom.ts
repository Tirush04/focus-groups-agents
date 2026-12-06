import type { Highlight, ObjectionType, Phase, Score } from './api'
import type { StudyState } from './studyState'

export const STEPS: { id: Exclude<Phase, 'done'>; label: string }[] = [
  { id: 'brief', label: 'Brief' }, { id: 'panel', label: 'Panel' }, { id: 'reactions', label: 'First reactions' },
  { id: 'rounds', label: 'Discussion' }, { id: 'vote', label: 'Vote' }, { id: 'report', label: 'Report' },
]

export function stepStates(s: Pick<StudyState, 'phase' | 'status'>) {
  const current = s.status === 'done' ? STEPS.length : STEPS.findIndex(x => x.id === s.phase)
  return STEPS.map((step, i) => ({ ...step, state: i < current ? 'done' : i === current ? 'active' : 'todo' }) as
    { id: Exclude<Phase, 'done'>; label: string; state: 'done' | 'active' | 'todo' })
}

/** One line saying exactly where the study is. Also used for the browser tab title. */
export function progressLabel(s: StudyState): string {
  if (s.status === 'done') return 'Report ready'
  if (s.status === 'review') return 'Waiting for your review'
  switch (s.phase) {
    case 'brief': return 'Reading your brief'
    case 'panel': return 'Building the panel'
    case 'reactions': {
      const n = s.turns.filter(t => t.kind === 'answer' && t.round === 0).length
      return `First reactions, ${n} of ${s.panelSize}`
    }
    case 'rounds': return `Discussion, round ${s.round} of ${s.rounds}`
    case 'vote': return `Final vote, ${s.polled} of ${s.panelSize} in`
    default: return 'Writing the report'
  }
}

/** The silent step the app is waiting on, so the screen can say so instead of looking idle. */
export function waitingOn(s: StudyState): 'moderator' | 'vote' | null {
  if (s.phase === 'vote') return 'vote'
  const asked = s.turns.some(t => t.kind === 'question' && t.round === s.round)
  return s.phase === 'rounds' && !asked ? 'moderator' : null
}

export function mood(highlights: Highlight[]) {
  const count = (k: Highlight['kind']) => highlights.filter(h => h.kind === k).length
  const good = count('good'), bad = count('bad'), idea = count('idea')
  const lean = good + bad ? good / (good + bad) : null  // 0 = all worries, 1 = all praise
  const label = lean === null ? 'Listening' : lean < 0.35 ? 'Worried' : lean < 0.65 ? 'Mixed' : 'Keen'
  return { good, bad, idea, lean, label }
}

export type Part = { text: string; kind?: Highlight['kind'] }

/** Cuts one panelist's answer into plain and highlighted parts. Overlapping highlights keep the first. */
export function splitByHighlights(text: string, persona: number, highlights: Highlight[]): Part[] {
  const spans = highlights
    .filter(h => h.persona === persona && h.quote && text.includes(h.quote))
    .map(h => ({ start: text.indexOf(h.quote), end: text.indexOf(h.quote) + h.quote.length, kind: h.kind }))
    .sort((a, b) => a.start - b.start)
  const parts: Part[] = []
  let at = 0
  for (const sp of spans) {
    if (sp.start < at) continue
    if (sp.start > at) parts.push({ text: text.slice(at, sp.start) })
    parts.push({ text: text.slice(sp.start, sp.end), kind: sp.kind })
    at = sp.end
  }
  if (at < text.length) parts.push({ text: text.slice(at) })
  return parts.length ? parts : [{ text }]
}

// ---- Call the room ------------------------------------------------------------------------------
export type Guess = { avg: number | null; critic: number | null; complaint: ObjectionType | null }
export const NO_GUESS: Guess = { avg: null, critic: null, complaint: null }
export const COMPLAINTS: { id: Exclude<ObjectionType, 'other'>; label: string }[] = [
  { id: 'price', label: 'The price' }, { id: 'trust', label: "Doubt it works" },
  { id: 'no_need', label: "Don't need it" }, { id: 'hassle', label: 'Too much hassle' },
]

export function reveal(guess: Guess, scores: Score[]) {
  const mean = scores.reduce((a, s) => a + s.purchase_intent, 0) / Math.max(1, scores.length)
  const lowest = Math.min(...scores.map(s => s.purchase_intent))
  const critics = scores.filter(s => s.purchase_intent === lowest).map(s => s.persona)
  const tally: Record<string, number> = {}
  for (const s of scores) if (s.objection_type && s.objection_type !== 'other') tally[s.objection_type] = (tally[s.objection_type] ?? 0) + 1
  const top = Math.max(0, ...Object.values(tally))
  const complaints = top ? (Object.keys(tally).filter(k => tally[k] === top) as ObjectionType[]) : null

  const avg = { actual: +mean.toFixed(1), hit: guess.avg !== null && Math.abs(guess.avg - mean) <= 0.5 }  // ties favor the guesser
  const critic = { actual: critics, hit: guess.critic !== null && critics.includes(guess.critic) }
  const complaint = { actual: complaints, hit: !!complaints && guess.complaint !== null && complaints.includes(guess.complaint) }
  return { avg, critic, complaint, hits: +avg.hit + +critic.hit + +complaint.hit, asked: complaints ? 3 : 2 }
}

const key = (id: number) => `guess:${id}`
export function loadGuess(id: number): Guess {
  try { return { ...NO_GUESS, ...JSON.parse(localStorage.getItem(key(id)) ?? '{}') } } catch { return NO_GUESS }
}
export function saveGuess(id: number, g: Guess) {
  try { localStorage.setItem(key(id), JSON.stringify(g)) } catch { /* private mode: the guess just won't survive a reload */ }
}
