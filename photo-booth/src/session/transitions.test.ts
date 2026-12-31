// What each event changes in each phase, and what a restore starts over.
import { describe, expect, it } from 'vitest'
import { reduceSession, restoreSession, type Phase, type Session, type SessionEvent } from './machine.ts'

const phases: Phase[] = ['countdown', 'waiting', 'capturing', 'showing', 'review', 'ended']

const session = (phase: Phase, more: Partial<Session> = {}): Session => ({
  phase,
  mode: 'countdown',
  countdownSeconds: 4,
  showSeconds: 2,
  total: 3,
  index: 1,
  photos: ['a', null, null],
  remaining: 3,
  retake: null,
  confirmingQuit: false,
  ...more,
})

/** The changed fields only, or `same` when the state is returned untouched. */
const change = (before: Session, after: Session) =>
  after === before
    ? 'same'
    : Object.fromEntries(Object.entries(after).filter(([k, v]) => JSON.stringify(before[k as keyof Session]) !== JSON.stringify(v)))

const on = (phase: Phase, event: SessionEvent, more: Partial<Session> = {}) => {
  const before = session(phase, more)
  return change(before, reduceSession(before, event))
}

/** The events the quit dialog pauses, each in a phase where it does something. */
const shooting: [Phase, SessionEvent][] = [
  ['countdown', { type: 'tick' }],
  ['showing', { type: 'tick' }],
  ['waiting', { type: 'shutter' }],
  ['capturing', { type: 'captured', uri: 'new' }],
  ['capturing', { type: 'captureFailed' }],
  ['review', { type: 'retake', frame: 1 }],
  ['review', { type: 'picked', frame: 0, uri: 'picked' }],
]

describe('shooting events', () => {
  it('counts down, then captures', () => {
    expect(on('countdown', { type: 'tick' })).toEqual({ remaining: 2 })
    expect(on('countdown', { type: 'tick' }, { remaining: 1 })).toEqual({ phase: 'capturing', remaining: 0 })
  })

  it('shows, then moves to the next frame or to review', () => {
    expect(on('showing', { type: 'tick' })).toEqual({ remaining: 2 })
    expect(on('showing', { type: 'tick' }, { remaining: 1 })).toEqual({ phase: 'countdown', index: 2, remaining: 4 })
    expect(on('showing', { type: 'tick' }, { remaining: 1, mode: 'manual' })).toEqual({ phase: 'waiting', index: 2, remaining: 0 })
    expect(on('showing', { type: 'tick' }, { remaining: 1, index: 2 })).toEqual({ phase: 'review', remaining: 0 })
    expect(on('showing', { type: 'tick' }, { remaining: 1, retake: 1 })).toEqual({ phase: 'review', remaining: 0, retake: null })
  })

  it('takes the shutter, the photo, and a failed capture', () => {
    expect(on('waiting', { type: 'shutter' })).toEqual({ phase: 'capturing' })
    expect(on('capturing', { type: 'captured', uri: 'new' })).toEqual({ phase: 'showing', photos: ['a', 'new', null], remaining: 2 })
    expect(on('capturing', { type: 'captureFailed' })).toEqual({ phase: 'countdown', remaining: 4 })
    expect(on('capturing', { type: 'captureFailed' }, { mode: 'manual' })).toEqual({ phase: 'waiting', remaining: 0 })
  })

  it('retakes or picks a frame that exists, at review', () => {
    expect(on('review', { type: 'retake', frame: 2 })).toEqual({ phase: 'countdown', index: 2, retake: 2, remaining: 4 })
    expect(on('review', { type: 'retake', frame: 0 }, { mode: 'manual' })).toEqual({ phase: 'waiting', index: 0, retake: 0, remaining: 0 })
    expect(on('review', { type: 'retake', frame: 0 }, { mode: 'select' })).toMatchObject({ phase: 'countdown', retake: 0 })
    expect(on('review', { type: 'picked', frame: 0, uri: 'picked' })).toEqual({ index: 0, photos: ['picked', null, null] })
    for (const frame of [-1, 3]) {
      expect(on('review', { type: 'retake', frame })).toBe('same')
      expect(on('review', { type: 'picked', frame, uri: 'picked' })).toBe('same')
    }
  })

  it.each(phases)('are heard only in their own phase: %s', (phase) => {
    for (const [own, event] of shooting) {
      if (phase === own || (event.type === 'tick' && (phase === 'countdown' || phase === 'showing'))) continue
      expect([event.type, on(phase, event)]).toEqual([event.type, 'same'])
    }
  })

  it.each(shooting)('are paused by the quit dialog: %s %o', (phase, event) => {
    expect(on(phase, event, { confirmingQuit: true })).toBe('same')
  })
})

describe('leaving', () => {
  const live = phases.filter((p) => p !== 'ended')

  it.each(live)('asks, keeps going and quits from %s', (phase) => {
    expect(on(phase, { type: 'askQuit' })).toEqual({ confirmingQuit: true })
    expect(on(phase, { type: 'keepGoing' }, { confirmingQuit: true })).toEqual({ confirmingQuit: false })
    expect(on(phase, { type: 'quit' }, { confirmingQuit: true })).toEqual({ phase: 'ended', confirmingQuit: false })
    expect(on(phase, { type: 'quit' })).toBe('same')
  })

  it('finishes only from review', () => {
    expect(on('review', { type: 'finish' })).toEqual({ phase: 'ended' })
    expect(on('review', { type: 'finish' }, { confirmingQuit: true })).toEqual({ phase: 'ended' })
    for (const phase of live.filter((p) => p !== 'review')) expect(on(phase, { type: 'finish' })).toBe('same')
  })

  it('hears nothing once ended', () => {
    const events: SessionEvent[] = [{ type: 'askQuit' }, { type: 'keepGoing' }, { type: 'quit' }, { type: 'finish' }, ...shooting.map(([, e]) => e)]
    for (const event of events) expect(on('ended', event, { confirmingQuit: true })).toBe('same')
  })

  it('ignores an unknown event', () => {
    expect(on('review', { type: 'unknown' } as never)).toBe('same')
  })
})

describe('restoring', () => {
  const restored = (phase: Phase, more: Partial<Session> = {}) => {
    const before = session(phase, more)
    return change(before, restoreSession(before))
  }

  it('starts a countdown, wait or capture over', () => {
    for (const phase of ['countdown', 'waiting', 'capturing'] as const) {
      const after = restoreSession(session(phase, { confirmingQuit: true }))
      expect(after).toEqual(session('countdown', { remaining: 4 }))
      expect(restoreSession(session(phase, { mode: 'manual' }))).toEqual(session('waiting', { mode: 'manual', remaining: 0 }))
    }
  })

  it('moves on from a photo that was on show', () => {
    expect(restored('showing')).toEqual({ phase: 'countdown', index: 2, remaining: 4 })
    expect(restored('showing', { index: 2 })).toEqual({ phase: 'review', remaining: 0 })
    expect(restored('showing', { retake: 1 })).toEqual({ phase: 'review', remaining: 0, retake: null })
  })

  it('leaves review and an ended session as they were, with the quit dialog closed', () => {
    for (const phase of ['review', 'ended'] as const) {
      expect(restored(phase)).toEqual({})
      expect(restored(phase, { confirmingQuit: true })).toEqual({ confirmingQuit: false })
    }
  })
})
