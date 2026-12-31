// Characterization: every event from every phase, as whole states.
import { describe, expect, it } from 'vitest'
import { reduceSession, restoreSession, type Phase, type Session, type SessionEvent } from './machine.ts'
import type { CaptureMode } from '../events/config.ts'

const phases: Phase[] = ['countdown', 'waiting', 'capturing', 'showing', 'review', 'ended']
const events: SessionEvent[] = [
  { type: 'tick' },
  { type: 'shutter' },
  { type: 'captured', uri: 'new' },
  { type: 'captureFailed' },
  { type: 'retake', frame: 1 },
  { type: 'retake', frame: -1 },
  { type: 'retake', frame: 3 },
  { type: 'picked', frame: 0, uri: 'picked' },
  { type: 'picked', frame: 3, uri: 'picked' },
  { type: 'askQuit' },
  { type: 'keepGoing' },
  { type: 'quit' },
  { type: 'finish' },
  { type: 'unknown' } as never,
]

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

const variants: Partial<Session>[] = [
  {},
  { confirmingQuit: true },
  { remaining: 1 },
  { mode: 'manual', index: 2 },
  { mode: 'select', retake: 1 },
]

/** The changed fields only, or `same` when the state is returned untouched. */
const change = (before: Session, after: Session) =>
  after === before
    ? 'same'
    : JSON.stringify(Object.fromEntries(Object.entries(after).filter(([k, v]) => JSON.stringify(before[k as keyof Session]) !== JSON.stringify(v))))

describe.each(phases)('from %s', (phase) => {
  it('takes every event', () => {
    const table = variants.flatMap((more) => {
      const before = session(phase, more)
      return events.map((e) => `${JSON.stringify(more)} ${JSON.stringify(e)} -> ${change(before, reduceSession(before, e))}`)
    })
    expect(table).toMatchSnapshot()
  })

  it('restores', () => {
    const table = (['countdown', 'manual', 'select'] as CaptureMode[]).flatMap((mode) =>
      variants.map((more) => {
        const before = session(phase, { ...more, mode })
        return `${mode} ${JSON.stringify(more)} -> ${change(before, restoreSession(before))}`
      }),
    )
    expect(table).toMatchSnapshot()
  })
})
