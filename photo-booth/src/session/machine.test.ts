import { describe, expect, it } from 'vitest'
import { reduceSession, restoreSession, startSession, type Session, type SessionEvent } from './machine.ts'

const run = (s: Session, ...events: SessionEvent[]) => events.reduce(reduceSession, s)
const ticks = (n: number): SessionEvent[] => Array.from({ length: n }, () => ({ type: 'tick' }))
const shot = (uri: string): SessionEvent => ({ type: 'captured', uri })

describe('countdown mode', () => {
  it('counts down, captures, shows, and repeats for each frame, then reviews', () => {
    let s = startSession('countdown', 2, 3, 2)
    expect(s).toMatchObject({ phase: 'countdown', remaining: 3, index: 0 })

    s = run(s, ...ticks(3))
    expect(s.phase).toBe('capturing')

    s = run(s, shot('a.jpg'))
    expect(s).toMatchObject({ phase: 'showing', remaining: 2 })

    s = run(s, ...ticks(2))
    expect(s).toMatchObject({ phase: 'countdown', index: 1, remaining: 3 })

    s = run(s, ...ticks(3), shot('b.jpg'), ...ticks(2))
    expect(s.phase).toBe('review')
    expect(s.photos).toEqual(['a.jpg', 'b.jpg'])
  })
})

describe('manual mode', () => {
  it('waits for the shutter, shows each photo for the show time, and ignores the clock while waiting', () => {
    let s = startSession('manual', 2, 5, 2)
    expect(s.phase).toBe('waiting')

    s = run(s, ...ticks(60))
    expect(s.phase).toBe('waiting') // never times out

    s = run(s, { type: 'shutter' }, shot('a.jpg'), ...ticks(2))
    expect(s).toMatchObject({ phase: 'waiting', index: 1 })

    s = run(s, { type: 'shutter' }, shot('b.jpg'), ...ticks(2))
    expect(s.phase).toBe('review')
  })
})

describe('select mode', () => {
  const picked = (frame: number, uri: string): SessionEvent => ({ type: 'picked', frame, uri })

  it('starts at review with every frame empty, and the clock does nothing', () => {
    const s = startSession('select', 3, 5, 5)
    expect(s).toMatchObject({ phase: 'review', photos: [null, null, null] })
    expect(run(s, ...ticks(10))).toEqual(s)
  })

  it('fills frames one at a time, and a later pick replaces the photo', () => {
    let s = run(startSession('select', 2, 5, 5), picked(0, 'a'), picked(1, 'b'))
    expect(s.photos).toEqual(['a', 'b'])
    s = run(s, picked(0, 'a2'))
    expect(s).toMatchObject({ phase: 'review', photos: ['a2', 'b'] })
  })

  it('ignores a pick for a frame that does not exist', () => {
    const s = startSession('select', 2, 5, 5)
    expect(run(s, picked(2, 'x'), picked(-1, 'x'))).toBe(s)
  })

  it('retakes with a countdown, since there is no shutter, and returns to review', () => {
    let s = run(startSession('select', 2, 2, 1), picked(0, 'a'), { type: 'retake', frame: 1 })
    expect(s).toMatchObject({ phase: 'countdown', remaining: 2 })
    s = run(s, ...ticks(2), shot('b'), ...ticks(1))
    expect(s).toMatchObject({ phase: 'review', photos: ['a', 'b'] })
  })

  it('a picked photo is accepted in every mode, at review only', () => {
    const counting = startSession('countdown', 2, 3, 1)
    expect(run(counting, picked(0, 'x'))).toBe(counting)
    const review = run(counting, ...ticks(3), shot('a'), ...ticks(1), ...ticks(3), shot('b'), ...ticks(1))
    expect(run(review, picked(1, 'c')).photos).toEqual(['a', 'c'])
  })

  it('restores a select session as it was', () => {
    const s = run(startSession('select', 2, 5, 5), picked(0, 'a'))
    expect(restoreSession(s)).toEqual(s)
  })
})

describe('capture failure', () => {
  it('tries the same frame again and keeps the photos already taken', () => {
    let s = run(startSession('countdown', 2, 1, 1), ...ticks(1), shot('a.jpg'), ...ticks(1), ...ticks(1))
    expect(s).toMatchObject({ phase: 'capturing', index: 1 })

    s = run(s, { type: 'captureFailed' })

    expect(s).toMatchObject({ phase: 'countdown', index: 1 })
    expect(s.photos[0]).toBe('a.jpg')
  })
})

describe('retake', () => {
  const review = () =>
    run(startSession('countdown', 3, 1, 1), ...ticks(1), shot('a'), ...ticks(1), ...ticks(1), shot('b'), ...ticks(1), ...ticks(1), shot('c'), ...ticks(1))

  it('replaces only that frame, then returns to review', () => {
    let s = review()
    expect(s.phase).toBe('review')

    s = run(s, { type: 'retake', frame: 1 }, ...ticks(1), shot('b2'), ...ticks(1))

    expect(s.phase).toBe('review')
    expect(s.photos).toEqual(['a', 'b2', 'c'])
  })

  it('works in manual mode with the shutter', () => {
    let s = run(startSession('manual', 1, 1, 1), { type: 'shutter' }, shot('a'), ...ticks(1))
    s = run(s, { type: 'retake', frame: 0 })
    expect(s.phase).toBe('waiting')
    s = run(s, { type: 'shutter' }, shot('a2'), ...ticks(1))
    expect(s).toMatchObject({ phase: 'review', photos: ['a2'] })
  })

  it('is only offered from review', () => {
    const s = startSession('countdown', 2, 3, 1)
    expect(run(s, { type: 'retake', frame: 0 })).toBe(s)
  })
})

describe('quit', () => {
  it('pauses the clock while asking, and keep going resumes where it was', () => {
    let s = run(startSession('countdown', 2, 3, 1), ...ticks(1))
    expect(s.remaining).toBe(2)

    s = run(s, { type: 'askQuit' }, ...ticks(10))
    expect(s).toMatchObject({ phase: 'countdown', remaining: 2, confirmingQuit: true })

    s = run(s, { type: 'keepGoing' }, ...ticks(1))
    expect(s.remaining).toBe(1)
  })

  it('ends the session only after confirmation, from any phase', () => {
    const states = [
      startSession('countdown', 2, 3, 1),
      startSession('manual', 2, 3, 1),
      run(startSession('manual', 2, 3, 1), { type: 'shutter' }),
      run(startSession('manual', 2, 3, 1), { type: 'shutter' }, shot('a')),
    ]
    for (const s of states) {
      expect(run(s, { type: 'quit' }).phase).toBe(s.phase) // not asked: ignored
      expect(run(s, { type: 'askQuit' }, { type: 'quit' }).phase).toBe('ended')
    }
  })

  it('a photo that finishes while the dialog is open is not lost on keep going', () => {
    // The camera can finish while the dialog is up: the photo is still stored.
    const s = run(startSession('manual', 1, 1, 1), { type: 'shutter' }, { type: 'askQuit' })
    expect(run(s, { type: 'keepGoing' }).phase).toBe('capturing')
  })
})

describe('no automatic discard', () => {
  it('stays in review for any number of ticks', () => {
    const s = run(startSession('manual', 1, 1, 1), { type: 'shutter' }, shot('a'), ...ticks(1), ...ticks(100000))
    expect(s.phase).toBe('review')
  })

  it('ends on finish from review only', () => {
    const s = run(startSession('manual', 1, 1, 1), { type: 'shutter' })
    expect(run(s, { type: 'finish' }).phase).toBe('capturing')
    const r = run(s, shot('a'), ...ticks(1))
    expect(run(r, { type: 'finish' }).phase).toBe('ended')
  })
})

describe('restoreSession', () => {
  it('starts an interrupted countdown or capture over, keeping the photos already taken', () => {
    const mid = run(startSession('countdown', 3, 4, 2), ...ticks(4), shot('a'), ...ticks(2), ...ticks(2))
    expect(mid).toMatchObject({ phase: 'countdown', index: 1 })
    expect(restoreSession(run(mid, ...ticks(1)))).toMatchObject({ phase: 'countdown', index: 1, remaining: 4, photos: ['a', null, null] })

    const capturing = run(mid, ...ticks(4))
    expect(capturing.phase).toBe('capturing')
    expect(restoreSession(capturing)).toMatchObject({ phase: 'countdown', index: 1, photos: ['a', null, null] })
  })

  it('manual mode goes back to waiting for the shutter', () => {
    const s = run(startSession('manual', 2, 4, 2), { type: 'shutter' })
    expect(restoreSession(s).phase).toBe('waiting')
  })

  it('moves on from a photo that was being shown, to the next shot or to review', () => {
    const showing = run(startSession('countdown', 2, 1, 5), ...ticks(1), shot('a'))
    expect(restoreSession(showing)).toMatchObject({ phase: 'countdown', index: 1 })
    const last = run(showing, ...ticks(5), ...ticks(1), shot('b'))
    expect(restoreSession(last)).toMatchObject({ phase: 'review', photos: ['a', 'b'] })
  })

  it('leaves review as it was, and closes the quit dialog', () => {
    const review = run(startSession('manual', 1, 1, 1), { type: 'shutter' }, shot('a'), ...ticks(1), { type: 'askQuit' })
    expect(restoreSession(review)).toMatchObject({ phase: 'review', confirmingQuit: false, photos: ['a'] })
  })
})
