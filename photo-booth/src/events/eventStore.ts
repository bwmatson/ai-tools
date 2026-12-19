import { appDb } from '../db/appDb.ts'
import { templateFiles } from './files.ts'
import { EventStore } from './store.ts'

const newId = () => `ev-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`

let store: Promise<EventStore> | null = null

/** The app's event store, opened once. */
export function eventStore(): Promise<EventStore> {
  store ??= appDb().then((db) => new EventStore(db, templateFiles, newId))
  return store
}
