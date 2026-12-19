import { beforeEach, describe, expect, it } from 'vitest'
import { testDb } from '../db/testDb.ts'
import { DEFAULT_SETTINGS, type EventSettings, type TemplateInfo } from './config.ts'
import { EventStore, type TemplateFiles } from './store.ts'

/** Template copies in a map: eventId -> the picked file it was first copied from. */
class FakeFiles implements TemplateFiles {
  copies = new Map<string, string>()
  async store(fromUri: string, eventId: string) {
    // Copying another event's copy (a duplicate) traces back to that event's source.
    const fromEvent = /templates\/(.+)\.png$/.exec(fromUri)?.[1]
    this.copies.set(eventId, fromEvent ? this.copies.get(fromEvent)! : fromUri)
    return `file:///templates/${eventId}.png`
  }
  async remove(eventId: string) {
    this.copies.delete(eventId)
  }
}

const template: TemplateInfo = {
  file: 'file:///cache/picked.png',
  name: 'wedding.png',
  width: 1200,
  height: 1800,
  detectMode: 'alpha',
  frames: [{ x: 0.1, y: 0.1, w: 0.3, h: 0.3 }],
}
const wedding: EventSettings = { ...DEFAULT_SETTINGS, name: 'Smith Wedding', template, mode: 'manual', showSeconds: 7 }

let files: FakeFiles
let store: EventStore
let n: number
beforeEach(async () => {
  files = new FakeFiles()
  n = 0
  store = new EventStore(await testDb(), files, () => `ev${++n}`)
})

describe('EventStore', () => {
  it('saves an event with its own copy of the template', async () => {
    const saved = await store.save(wedding, 100)

    expect(saved).toMatchObject({ id: 'ev1', name: 'Smith Wedding', mode: 'manual', showSeconds: 7, lastUsedAt: 100 })
    expect(saved.template?.file).toBe('file:///templates/ev1.png')
    expect(files.copies.get('ev1')).toBe('file:///cache/picked.png')
  })

  it('updates the event of the same name (any case) instead of adding one', async () => {
    await store.save(wedding, 100)

    const again = await store.save({ ...wedding, name: 'smith wedding', countdownSeconds: 9 }, 200)

    expect(again.id).toBe('ev1')
    expect(await store.list()).toHaveLength(1)
    expect(again).toMatchObject({ name: 'smith wedding', countdownSeconds: 9, lastUsedAt: 200 })
  })

  it('saves a renamed event as a new one and leaves the original alone', async () => {
    const original = await store.save(wedding, 100)

    await store.save({ ...original, name: 'Lee 40th', mode: 'countdown' }, 200)

    expect((await store.list()).map((e) => e.name)).toEqual(['Lee 40th', 'Smith Wedding'])
    expect((await store.get('ev1'))?.mode).toBe('manual')
  })

  it('lists the most recently used first', async () => {
    await store.save(wedding, 100)
    await store.save({ ...wedding, name: 'Lee 40th' }, 300)
    await store.save({ ...wedding, name: 'Smith Wedding' }, 500)

    expect((await store.list()).map((e) => e.name)).toEqual(['Smith Wedding', 'Lee 40th'])
  })

  it('duplicates every setting and the template under a new name; the copy is independent', async () => {
    await store.save(wedding, 100)

    const copy = await store.duplicate('ev1', 'Smith Wedding (copy)', 200)
    await store.save({ ...copy, subject: 'Changed' }, 300)

    expect(copy).toMatchObject({ id: 'ev2', mode: 'manual', showSeconds: 7, accountId: null, subject: wedding.subject })
    expect(copy.template?.frames).toEqual(template.frames)
    expect(files.copies.get('ev2')).toBe('file:///cache/picked.png')
    expect((await store.get('ev1'))?.subject).toBe(wedding.subject)
  })

  it('refuses to duplicate under a name an event already has', async () => {
    await store.save(wedding, 100)

    await expect(store.duplicate('ev1', 'SMITH WEDDING', 200)).rejects.toThrow(/already exists/)
  })

  it('deletes an event and its template copy', async () => {
    await store.save(wedding, 100)

    await store.delete('ev1')

    expect(await store.list()).toEqual([])
    expect(files.copies.has('ev1')).toBe(false)
  })

  it('saves an event without a template', async () => {
    expect((await store.save({ ...wedding, template: null }, 100)).template).toBeNull()
  })
})
