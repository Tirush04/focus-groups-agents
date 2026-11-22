import type { Persona, Score, Spec, Status, StudyDetail, StudyEvent, Turn } from './api'

export type StudyState = {
  status: Status; error: string | null; spec: Spec | null; personas: Persona[]
  turns: Turn[]; live: Record<number, string>; scores: Score[]; report: string; cost: number
  interviews: StudyDetail['interviews']; ended: boolean
}

export const initialState: StudyState = {
  status: 'pending', error: null, spec: null, personas: [], turns: [], live: {}, scores: [],
  report: '', cost: 0, interviews: {}, ended: false,
}

export function fromDetail(d: StudyDetail): StudyState {
  return {
    ...initialState, status: d.status, error: d.error, spec: d.spec, personas: d.personas,
    turns: d.turns.map(t => ({ round: t.round, persona: t.persona_idx, kind: t.kind, text: t.text })),
    scores: d.scores, report: d.report_md ?? '', cost: d.cost_usd, interviews: d.interviews,
  }
}

/** Pure reducer over the backend's event stream (see backend/app/panel.py for the event types). */
export function applyEvent(s: StudyState, e: StudyEvent): StudyState {
  switch (e.type) {
    case 'snapshot': return { ...fromDetail(e.study as StudyDetail), ended: s.ended }
    case 'status': return { ...s, status: e.status as Status, error: (e.error as string) ?? s.error }
    case 'spec': return { ...s, spec: e.spec as Spec }
    case 'personas': return { ...s, personas: e.personas as Persona[] }
    case 'turn_start': return { ...s, live: { ...s.live, [e.persona as number]: '' } }
    case 'delta': {
      const p = e.persona as number
      return { ...s, live: { ...s.live, [p]: (s.live[p] ?? '') + (e.text as string) } }
    }
    case 'turn': {
      if (e.kind === 'score') return s
      const live = { ...s.live }
      if (e.persona !== null) delete live[e.persona as number]
      return { ...s, live, turns: [...s.turns, { round: e.round, persona: e.persona, kind: e.kind, text: e.text } as Turn] }
    }
    case 'cost': return { ...s, cost: e.usd as number }
    case 'scores':
      return { ...s, scores: (e.scores as Omit<Score, 'persona'>[]).map((sc, i) => ({ ...sc, persona: i })) }
    case 'report_delta': return { ...s, report: s.report + (e.text as string) }
    case 'report': return { ...s, report: e.markdown as string }
    case 'end': return { ...s, ended: true, live: {} }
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
