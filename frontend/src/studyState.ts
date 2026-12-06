import type { Highlight, Persona, Phase, Quote, Score, Spec, Status, StudyDetail, StudyEvent, Turn } from './api'

export type StudyState = {
  status: Status; error: string | null; spec: Spec | null; personas: Persona[]
  turns: Turn[]; live: Record<number, string>; scores: Score[]; report: string; quotes: Quote[]; cost: number
  interviews: StudyDetail['interviews']; ended: boolean
  highlights: Highlight[]; phase: Phase; round: number; polled: number
  panelSize: number; rounds: number; startedMs: number | null; speaker: number | null
}

export const initialState: StudyState = {
  status: 'pending', error: null, spec: null, personas: [], turns: [], live: {}, scores: [],
  report: '', quotes: [], cost: 0, interviews: {}, ended: false,
  highlights: [], phase: 'brief', round: 0, polled: 0, panelSize: 0, rounds: 0, startedMs: null, speaker: null,
}

/** The server stores UTC without a zone marker; read it as UTC, not local time. */
const utcMs = (iso: string) => Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + 'Z')

/** Where a stored study stopped, from what it holds (events are not kept once a study ends). */
function phaseFromData(d: StudyDetail): Phase {
  if (d.status === 'done') return 'done'
  if (d.report_md || d.scores.length) return 'report'
  const answers = d.turns.filter(t => t.kind === 'answer')
  if (answers.some(t => t.round > 0)) return 'rounds'
  if (answers.length) return 'reactions'
  return d.personas.length ? 'reactions' : d.spec ? 'panel' : 'brief'
}

export function fromDetail(d: StudyDetail): StudyState {
  return {
    ...initialState, status: d.status, error: d.error, spec: d.spec, personas: d.personas, turns: d.turns,
    scores: d.scores, report: d.report_md ?? '', quotes: d.quotes ?? [], cost: d.cost_usd, interviews: d.interviews,
    highlights: d.highlights ?? [], phase: phaseFromData(d), panelSize: d.panel_size ?? d.personas.length,
    rounds: d.rounds ?? 0, round: Math.max(0, ...d.turns.map(t => t.round)), startedMs: d.created_at ? utcMs(d.created_at) : null,
  }
}

/** Keep the spotlight on whoever is still replying; only move on once they finish. */
const nextSpeaker = (s: StudyState, candidate: number) => (s.speaker !== null && s.speaker in s.live ? s.speaker : candidate)

/** Pure reducer over the backend's event stream (see backend/app/panel.py for the event types). */
export function applyEvent(s: StudyState, e: StudyEvent): StudyState {
  switch (e.type) {
    case 'snapshot': return fromDetail(e.study as StudyDetail)
    case 'status': return {
      ...s, status: e.status as Status, error: (e.error as string) ?? s.error,
      panelSize: (e.panel_size as number) ?? s.panelSize, rounds: (e.rounds as number) ?? s.rounds,
      startedMs: (e.started_ms as number) ?? s.startedMs, phase: e.status === 'done' ? 'done' : s.phase,
    }
    case 'phase': return { ...s, phase: e.phase as Phase, round: (e.round as number) ?? s.round }
    case 'polled': return { ...s, polled: e.count as number }
    case 'highlights': {
      const seen = new Set(s.highlights.map(h => `${h.persona}|${h.quote}`))
      const fresh = (e.items as Highlight[]).filter(h => !seen.has(`${h.persona}|${h.quote}`))
      return fresh.length ? { ...s, highlights: [...s.highlights, ...fresh] } : s
    }
    case 'spec': return { ...s, spec: e.spec as Spec }
    case 'personas': return { ...s, personas: e.personas as Persona[] }
    case 'turn_start': return { ...s, live: { ...s.live, [e.persona as number]: '' }, speaker: nextSpeaker(s, e.persona as number) }
    case 'delta': {
      const p = e.persona as number
      return { ...s, live: { ...s.live, [p]: (s.live[p] ?? '') + (e.text as string) }, speaker: nextSpeaker(s, p) }
    }
    case 'turn': {
      const live = { ...s.live }
      if (e.persona !== null) delete live[e.persona as number]
      return { ...s, live, turns: [...s.turns, { round: e.round, persona: e.persona, kind: e.kind, text: e.text, why: e.why } as Turn] }
    }
    case 'cost': return { ...s, cost: e.usd as number }
    case 'scores': return { ...s, scores: e.scores as Score[] }
    case 'report_delta': return { ...s, report: s.report + (e.text as string) }
    case 'report': return { ...s, report: e.markdown as string, quotes: (e.quotes as Quote[]) ?? [] }
    case 'end': return { ...s, ended: true, live: {}, speaker: null }
    default: return s
  }
}

export function intentBySegment(personas: Persona[], scores: Score[]) {
  const groups: Record<string, number[]> = {}
  for (const sc of scores) (groups[personas[sc.persona]?.segment ?? '?'] ??= []).push(sc.purchase_intent)
  return Object.entries(groups).map(([segment, v]) => ({
    segment, intent: +(v.reduce((a, b) => a + b, 0) / v.length).toFixed(2), n: v.length,
  }))
}
