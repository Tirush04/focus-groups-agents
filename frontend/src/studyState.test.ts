import { describe, expect, it } from 'vitest'
import { parseSSE, type Persona } from './api'
import { applyEvent, initialState, intentBySegment } from './studyState'

const persona = (segment: string) => ({ name: 'A', segment }) as Persona

describe('applyEvent', () => {
  it('accumulates streaming deltas then commits the turn', () => {
    let s = applyEvent(initialState, { type: 'turn_start', round: 0, persona: 1 })
    s = applyEvent(s, { type: 'delta', persona: 1, text: 'Hel' })
    s = applyEvent(s, { type: 'delta', persona: 1, text: 'lo' })
    expect(s.live[1]).toBe('Hello')
    s = applyEvent(s, { type: 'turn', round: 0, persona: 1, kind: 'answer', text: 'Hello' })
    expect(s.live[1]).toBeUndefined()
    expect(s.turns).toEqual([{ round: 0, persona: 1, kind: 'answer', text: 'Hello' }])
  })

  it('ignores score turns, indexes scores, and builds the report from deltas', () => {
    let s = applyEvent(initialState, { type: 'turn', round: 3, persona: 0, kind: 'score', text: 'q' })
    expect(s.turns).toHaveLength(0)
    s = applyEvent(s, { type: 'scores', scores: [{ purchase_intent: 4 }, { purchase_intent: 2 }] })
    expect(s.scores.map(x => x.persona)).toEqual([0, 1])
    s = applyEvent(s, { type: 'report_delta', text: '# Re' })
    s = applyEvent(s, { type: 'report_delta', text: 'port' })
    expect(s.report).toBe('# Report')
  })

  it('replaces state from a snapshot and marks the end', () => {
    const study = { status: 'done', error: null, spec: null, personas: [], scores: [], report_md: 'R',
      cost_usd: 0.5, interviews: {}, turns: [{ round: 0, persona_idx: null, kind: 'question', text: 'Q?' }] }
    let s = applyEvent(initialState, { type: 'snapshot', study })
    s = applyEvent(s, { type: 'end' })
    expect(s).toMatchObject({ status: 'done', report: 'R', cost: 0.5, ended: true })
    expect(s.turns[0]).toEqual({ round: 0, persona: null, kind: 'question', text: 'Q?' })
  })

  it('records failures', () => {
    const s = applyEvent(initialState, { type: 'status', status: 'failed', error: 'budget' })
    expect(s).toMatchObject({ status: 'failed', error: 'budget' })
  })
})

describe('parseSSE', () => {
  it('returns complete frames and keeps the partial tail', () => {
    const { events, rest } = parseSSE('data: {"type":"a"}\r\n\r\ndata: {"type":"b"}\n\ndata: {"ty')
    expect(events.map(e => e.type)).toEqual(['a', 'b'])
    expect(rest).toBe('data: {"ty')
  })
})

describe('intentBySegment', () => {
  it('averages purchase intent per segment', () => {
    const personas = [persona('budget'), persona('budget'), persona('fitness')]
    const scores = [4, 2, 5].map((purchase_intent, persona) =>
      ({ persona, purchase_intent, willingness_to_pay: '', top_driver: '', top_objection: '', quote: '' }))
    expect(intentBySegment(personas, scores)).toEqual([
      { segment: 'budget', intent: 3, n: 2 }, { segment: 'fitness', intent: 5, n: 1 }])
  })
})
