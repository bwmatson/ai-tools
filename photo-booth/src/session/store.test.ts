import { describe, expect, it } from 'vitest'
import { testDb } from '../db/testDb.ts'
import { initReview } from '../review/state.ts'
import { startSession } from './machine.ts'
import { SessionStore, type SavedSession } from './store.ts'

const saved = (id: string, eventId = 'e1'): SavedSession => ({
  id,
  eventId,
  session: startSession('manual', 2, 5, 5),
  sizes: { 'a.jpg': { w: 4000, h: 3000 } },
  review: initReview([{ x: 0, y: 0, w: 1, h: 0.5 }], [{ uri: 'a.jpg', w: 4000, h: 3000 }], { w: 600, h: 900 }),
  email: 'guest@exa',
})

describe('SessionStore', () => {
  it('round-trips a session exactly, including the review and the typed address', async () => {
    const store = new SessionStore(await testDb())
    await store.save(saved('s1'), 1)
    expect(await store.forEvent('e1')).toEqual(saved('s1'))
  })

  it('keeps one session per event, the latest', async () => {
    const store = new SessionStore(await testDb())
    await store.save(saved('s1'), 1)
    await store.save({ ...saved('s1'), email: 'guest@example.com' }, 2)
    await store.save(saved('s2', 'e2'), 3)
    expect((await store.forEvent('e1'))?.email).toBe('guest@example.com')
    expect((await store.forEvent('e2'))?.id).toBe('s2')
  })

  it('names the event of the most recently updated session', async () => {
    const store = new SessionStore(await testDb())
    expect(await store.latestEventId()).toBeNull()
    await store.save(saved('s1', 'e1'), 1)
    await store.save(saved('s2', 'e2'), 5)
    expect(await store.latestEventId()).toBe('e2')
  })

  it('forgets a session when it is deleted', async () => {
    const store = new SessionStore(await testDb())
    await store.save(saved('s1'), 1)
    await store.delete('s1')
    expect(await store.forEvent('e1')).toBeNull()
  })
})
