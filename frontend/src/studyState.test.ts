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

  it('stores scores and builds the report from deltas', () => {
    let s = applyEvent(initialState, { type: 'scores', scores: [{ persona: 1, purchase_intent: 4 }] })
    expect(s.scores).toEqual([{ persona: 1, purchase_intent: 4 }])
    s = applyEvent(s, { type: 'report_delta', text: '# Re' })
    s = applyEvent(s, { type: 'report_delta', text: 'port' })
    expect(s.report).toBe('# Report')
  })

  it('replaces state from a snapshot and marks the end', () => {
    const study = { status: 'done', error: null, spec: null, personas: [], scores: [], report_md: 'R',
      cost_usd: 0.5, interviews: {}, turns: [{ round: 0, persona: null, kind: 'question', text: 'Q?' }] }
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

describe('review gate, reasons and quotes', () => {
  it('waits for review, then takes the approved panel', () => {
    let s = applyEvent(initialState, { type: 'personas', personas: [persona('a'), persona('b')] })
    s = applyEvent(s, { type: 'status', status: 'review' })
    expect(s.status).toBe('review')
    s = applyEvent(s, { type: 'personas', personas: [persona('b')] })
    s = applyEvent(s, { type: 'status', status: 'running', panel_size: 1 })
    expect(s).toMatchObject({ status: 'running', panelSize: 1 })
    expect(s.personas).toHaveLength(1)
  })
  it('keeps why a question was asked and which quotes are real', () => {
    let s = applyEvent(initialState, { type: 'turn', round: 1, persona: null, kind: 'question', text: 'Q?', why: 'probe' })
    expect(s.turns[0].why).toBe('probe')
    s = applyEvent(s, { type: 'report', markdown: 'R', quotes: [{ quote: 'q', said_by: null }] })
    expect(s.quotes).toEqual([{ quote: 'q', said_by: null }])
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

describe('live room events', () => {
  it('learns the size of the study and when it started from the running status', () => {
    const s = applyEvent(initialState, { type: 'status', status: 'running', panel_size: 8, rounds: 3, started_ms: 1700000000000 })
    expect(s).toMatchObject({ status: 'running', panelSize: 8, rounds: 3, startedMs: 1700000000000 })
  })

  it('tracks the phase, the round and the votes in', () => {
    let s = applyEvent(initialState, { type: 'phase', phase: 'rounds', round: 2 })
    expect(s).toMatchObject({ phase: 'rounds', round: 2 })
    s = applyEvent(s, { type: 'phase', phase: 'vote' })
    expect(s).toMatchObject({ phase: 'vote', round: 2 })  // round kept when an event has none
    expect(applyEvent(s, { type: 'polled', count: 5 }).polled).toBe(5)
  })

  it('appends highlights without repeating one', () => {
    const item = { persona: 1, round: 0, kind: 'bad', label: 'Too pricey', quote: 'twelve bucks is steep' }
    let s = applyEvent(initialState, { type: 'highlights', items: [item] })
    s = applyEvent(s, { type: 'highlights', items: [item, { ...item, persona: 2 }] })
    expect(s.highlights.map(h => h.persona)).toEqual([1, 2])
  })

  it('remembers who is speaking and clears it at the end', () => {
    let s = applyEvent(initialState, { type: 'turn_start', persona: 3 })
    expect(s.speaker).toBe(3)
    s = applyEvent(s, { type: 'delta', persona: 5, text: 'hi' })
    expect(s.speaker).toBe(3)  // others streaming at the same time do not steal the spotlight
    s = applyEvent(s, { type: 'turn', round: 0, persona: 3, kind: 'answer', text: 'done' })
    s = applyEvent(s, { type: 'delta', persona: 5, text: ' more' })
    expect(s.speaker).toBe(5)  // once the speaker finishes, the next one in line takes over
    expect(applyEvent(s, { type: 'end' }).speaker).toBeNull()
  })

  it('rebuilds everything from a snapshot, reading the start time as UTC', () => {
    const study = { status: 'done', error: null, spec: null, personas: [], scores: [], report_md: 'R', cost_usd: 0, interviews: {},
      turns: [], highlights: [{ persona: 0, round: 0, kind: 'good', label: 'x', quote: 'y z' }], panel_size: 6, rounds: 2,
      created_at: '2026-12-06T15:44:33.123456' }
    const s = applyEvent(initialState, { type: 'snapshot', study })
    expect(s).toMatchObject({ phase: 'done', panelSize: 6, rounds: 2, startedMs: Date.UTC(2026, 11, 6, 15, 44, 33, 123) })
    expect(s.highlights).toHaveLength(1)
  })

  it('works out where a failed study stopped', () => {
    const base = { status: 'failed', error: 'boom', spec: { product_name: 'X' }, personas: [{}], scores: [], report_md: null, cost_usd: 0,
      interviews: {}, highlights: [], panel_size: 4, rounds: 2, created_at: '2026-12-06T15:00:00' }
    const phase = (turns: object[], personas: object[] = [{}]) =>
      applyEvent(initialState, { type: 'snapshot', study: { ...base, personas, turns } }).phase
    expect(phase([], [])).toBe('panel')  // plan made, nobody recruited yet
    expect(phase([])).toBe('reactions')  // panel ready, no answers yet
    expect(phase([{ round: 0, persona: 0, kind: 'answer', text: 'a' }])).toBe('reactions')
    expect(phase([{ round: 1, persona: 0, kind: 'answer', text: 'a' }])).toBe('rounds')
  })
})
