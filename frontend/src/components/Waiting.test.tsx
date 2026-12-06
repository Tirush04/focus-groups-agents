import { act, cleanup, render } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Waiting from './Waiting'

describe('Waiting', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => { cleanup(); vi.useRealTimers() })

  it('counts the seconds so a slow reply does not look like a hang', () => {
    const { container } = render(<Waiting />)
    expect(container.textContent).toContain('waiting 0s')
    act(() => { vi.advanceTimersByTime(7000) })
    expect(container.textContent).toContain('waiting 7s')
  })

  it('explains the delay once it gets long', () => {
    const { container } = render(<Waiting />)
    act(() => { vi.advanceTimersByTime(10000) })
    expect(container.textContent).not.toMatch(/slow/i)
    act(() => { vi.advanceTimersByTime(15000) })
    expect(container.textContent).toMatch(/free tier can be slow/i)
  })
})
