import { appDb } from '../db/appDb.ts'
import { SessionStore } from './store.ts'

let store: Promise<SessionStore> | null = null

export function sessionStore(): Promise<SessionStore> {
  store ??= appDb().then((db) => new SessionStore(db))
  return store
}
