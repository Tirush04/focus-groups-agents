import { beforeEach, expect, test } from 'vitest'
import { loadKey, readKey } from './api'

beforeEach(() => { localStorage.clear(); sessionStorage.clear() })

test.each([
  ['  AQ.Ab8-x_1234567 \n', 'gemini'], ['"AIzaSy1234567890"', 'gemini'], ['GEMINI_API_KEY=AIzaSy1234567890', 'gemini'],
  ['​AIzaSy12345 67890', 'gemini'], ['OPENAI_API_KEY="sk-proj-1234567890"', 'openai'], ['“sk-1234567890”', 'openai'], ['GROQ_API_KEY=gsk_1234567890', 'groq'],
])('a pasted key is cleaned up and its provider recognised: %s', (pasted, provider) => {
  for (const chosen of ['gemini', 'openai', 'groq'] as const) {
    const k = readKey(pasted, chosen)
    expect(k.provider).toBe(provider)
    expect(k.key).toMatch(/^(AQ\.Ab8-x_1234567|AIzaSy1234567890|sk-proj-1234567890|sk-1234567890|gsk_1234567890)$/)
  }
})

test('an unfamiliar key goes to the chosen provider', () => {
  expect(readKey('something-new-123', 'openai').provider).toBe('openai')
})

test.each(['', 'short', 'my kéy is 1234567', 'https://aistudio.google.com/api-keys', 'x'.repeat(501)])('not a key: %s', pasted => {
  expect(() => readKey(pasted, 'gemini')).toThrow("doesn't look like")
})

test('a Claude key is refused by name', () => { expect(() => readKey('sk-ant-api03-123456', 'gemini')).toThrow('Claude key') })

test('a key saved for a provider no longer offered is ignored', () => {
  localStorage.setItem('model-key', '{"provider":"anthropic","key":"sk-ant-1"}')
  expect(loadKey()).toBeNull()
  localStorage.setItem('model-key', 'broken')
  expect(loadKey()).toBeNull()
})
