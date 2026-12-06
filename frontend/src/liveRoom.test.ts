import { beforeEach, describe, expect, it } from 'vitest'
import type { Highlight, Score } from './api'
import { loadGuess, mood, progressLabel, reveal, saveGuess, splitByHighlights, stepStates, waitingOn } from './liveRoom'
import { initialState } from './studyState'

const hl = (persona: number, kind: Highlight['kind'], quote: string, label = 'A point'): Highlight =>
  ({ persona, round: 0, kind, label, quote })
const score = (persona: number, intent: number, objection_type?: Score['objection_type']): Score =>
  ({ persona, purchase_intent: intent, willingness_to_pay: '', top_driver: '', top_objection: '', quote: '', objection_type })

describe('stepStates', () => {
  const states = (s: Partial<typeof initialState>) => stepStates({ ...initialState, ...s }).map(x => x.state)

  it('marks earlier steps done, the current one active, later ones todo', () => {
    expect(states({ phase: 'reactions' })).toEqual(['done', 'done', 'active', 'todo', 'todo', 'todo'])
    expect(states({ phase: 'brief' })).toEqual(['active', 'todo', 'todo', 'todo', 'todo', 'todo'])
  })

  it('shows everything done once the study is done', () => {
    expect(states({ phase: 'report', status: 'done' })).toEqual(Array(6).fill('done'))
  })
})

describe('progressLabel', () => {
  it('says exactly where the study is', () => {
    expect(progressLabel({ ...initialState, phase: 'brief' })).toBe('Reading your brief')
    expect(progressLabel({ ...initialState, phase: 'rounds', round: 2, rounds: 3 })).toBe('Discussion, round 2 of 3')
    expect(progressLabel({ ...initialState, phase: 'vote', polled: 5, panelSize: 8 })).toBe('Final vote, 5 of 8 in')
    const turns = [0, 1, 2].map(p => ({ round: 0, persona: p, kind: 'answer' as const, text: 'x' }))
    expect(progressLabel({ ...initialState, phase: 'reactions', panelSize: 8, turns })).toBe('First reactions, 3 of 8')
    expect(progressLabel({ ...initialState, status: 'done' })).toBe('Report ready')
  })
})

describe('mood', () => {
  it('waits for evidence, then leans with the good-to-bad balance', () => {
    expect(mood([]).label).toBe('Listening')
    expect(mood([hl(0, 'idea', 'a free tier would help')]).label).toBe('Listening')
    const worried = mood([hl(0, 'bad', 'too steep for me'), hl(1, 'bad', 'one more app'), hl(2, 'bad', 'not for me'), hl(3, 'good', 'saves me time')])
    expect(worried).toMatchObject({ good: 1, bad: 3, idea: 0, label: 'Worried' })
    expect(mood([hl(0, 'good', 'saves me time'), hl(1, 'bad', 'too steep for me')]).label).toBe('Mixed')
    expect(mood([hl(0, 'good', 'saves me time'), hl(1, 'good', 'love the lists'), hl(2, 'bad', 'too steep')]).label).toBe('Keen')
  })
})

describe('splitByHighlights', () => {
  const text = 'Honestly, twelve bucks is steep, but it would cut my waste.'
  it('marks the words a highlight points at, for that panelist only', () => {
    const parts = splitByHighlights(text, 1, [hl(1, 'bad', 'twelve bucks is steep'), hl(2, 'good', 'cut my waste'), hl(1, 'good', 'cut my waste')])
    expect(parts).toEqual([
      { text: 'Honestly, ' }, { text: 'twelve bucks is steep', kind: 'bad' }, { text: ', but it would ' },
      { text: 'cut my waste', kind: 'good' }, { text: '.' },
    ])
  })
  it('leaves text alone when nothing matches and skips overlapping highlights', () => {
    expect(splitByHighlights(text, 1, [hl(1, 'bad', 'not in the text')])).toEqual([{ text }])
    const parts = splitByHighlights(text, 1, [hl(1, 'bad', 'twelve bucks is steep'), hl(1, 'idea', 'bucks is steep, but')])
    expect(parts.filter(p => p.kind)).toHaveLength(1)
    expect(parts.map(p => p.text).join('')).toBe(text)
  })
})

describe('reveal (Call the room)', () => {
  const scores = [score(0, 2, 'price'), score(1, 1, 'price'), score(2, 4, 'trust'), score(3, 1, 'other')]

  it('scores all three calls', () => {
    const r = reveal({ avg: 2, critic: 1, complaint: 'price' }, scores)
    expect(r).toMatchObject({ hits: 3, asked: 3 })
    expect(r.avg).toMatchObject({ actual: 2, hit: true })
    expect(r.critic.actual).toEqual([1, 3])  // two panelists tied for the lowest score
    expect(r.complaint.actual).toEqual(['price'])
  })

  it('counts near misses on the average only within half a point, and ties in the guesser favor', () => {
    expect(reveal({ avg: 3, critic: null, complaint: null }, scores).avg.hit).toBe(false)  // mean is 2
    expect(reveal({ avg: 3, critic: null, complaint: null }, [score(0, 2), score(1, 3)]).avg.hit).toBe(true)  // mean 2.5
    expect(reveal({ avg: 1, critic: 3, complaint: 'trust' }, scores)).toMatchObject({ hits: 1, asked: 3 })
  })

  it('skips the complaint question when the data has no complaint types (older studies)', () => {
    const r = reveal({ avg: 2, critic: 0, complaint: 'price' }, [score(0, 2), score(1, 3)])
    expect(r.complaint.actual).toBeNull()
    expect(r.asked).toBe(2)
  })

  it('treats a missing guess as a miss that is still asked', () => {
    expect(reveal({ avg: null, critic: null, complaint: null }, scores)).toMatchObject({ hits: 0, asked: 3 })
  })
})

describe('guess storage', () => {
  beforeEach(() => localStorage.clear())
  it('keeps a guess per study across reloads', () => {
    saveGuess(7, { avg: 3, critic: 2, complaint: 'trust' })
    expect(loadGuess(7)).toEqual({ avg: 3, critic: 2, complaint: 'trust' })
    expect(loadGuess(8)).toEqual({ avg: null, critic: null, complaint: null })
  })
  it('survives corrupted storage', () => {
    localStorage.setItem('guess:9', '{not json')
    expect(loadGuess(9)).toEqual({ avg: null, critic: null, complaint: null })
  })
})

describe('waitingOn', () => {
  const base = { ...initialState, status: 'running' as const }
  it('names the silent step the app is waiting on', () => {
    expect(waitingOn({ ...base, phase: 'rounds', round: 2, turns: [{ round: 1, persona: null, kind: 'question', text: 'q' }] })).toBe('moderator')
    expect(waitingOn({ ...base, phase: 'rounds', round: 2, turns: [{ round: 2, persona: null, kind: 'question', text: 'q' }] })).toBeNull()
    expect(waitingOn({ ...base, phase: 'vote' })).toBe('vote')
    expect(waitingOn({ ...base, phase: 'reactions' })).toBeNull()
  })
})
