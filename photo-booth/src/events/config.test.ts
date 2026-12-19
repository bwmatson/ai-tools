import { describe, expect, it } from 'vitest'
import { DEFAULT_SETTINGS, clampSeconds, copyName, modeLabel, newEventSettings, startProblem, type EventSettings } from './config.ts'

const template = { file: 'f', name: 't.png', width: 10, height: 10, detectMode: 'alpha' as const, frames: [{ x: 0, y: 0, w: 1, h: 1 }] }

describe('startProblem', () => {
  it('needs a name, a template, at least one frame and a saved account', () => {
    const ok = { ...DEFAULT_SETTINGS, name: 'A', template, accountId: 'acc1' }
    expect(startProblem({ ...ok, name: '  ' }, ['acc1'])).toBe('name')
    expect(startProblem({ ...ok, template: null }, ['acc1'])).toBe('template')
    expect(startProblem({ ...ok, template: { ...template, frames: [] } }, ['acc1'])).toBe('frames')
    expect(startProblem({ ...ok, accountId: null }, ['acc1'])).toBe('account')
    expect(startProblem(ok, [])).toBe('account') // its account was deleted
    expect(startProblem(ok, ['acc1'])).toBeNull()
  })
})

describe('newEventSettings', () => {
  it('keeps the last event’s settings but not its name or template', () => {
    const last: EventSettings = { ...DEFAULT_SETTINGS, name: 'Old', template, mode: 'manual', countdownSeconds: 8, subject: 'Hi', accountId: 'a1' }

    expect(newEventSettings(last)).toEqual({ ...last, name: '', template: null })
  })

  it('uses the defaults when there is no previous event', () => {
    expect(newEventSettings(null)).toEqual(DEFAULT_SETTINGS)
  })
})

describe('copyName', () => {
  it('adds (copy), then numbers it, ignoring case', () => {
    expect(copyName('Party', ['Party'])).toBe('Party (copy)')
    expect(copyName('Party', ['Party', 'party (COPY)'])).toBe('Party (copy 2)')
  })
})

describe('clampSeconds', () => {
  it('keeps timers between 1 and 15 whole seconds', () => {
    expect([0, 3.4, 99].map(clampSeconds)).toEqual([1, 3, 15])
  })
})

describe('modeLabel', () => {
  it('names each mode; manual keeps its stored name', () => {
    expect(modeLabel({ mode: 'countdown', countdownSeconds: 5 })).toBe('countdown 5s')
    expect(modeLabel({ mode: 'manual', countdownSeconds: 5 })).toBe('manual capture')
    expect(modeLabel({ mode: 'select', countdownSeconds: 5 })).toBe('manual select')
  })
})
