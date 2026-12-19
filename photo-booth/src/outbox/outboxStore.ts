import { appDb } from '../db/appDb.ts'
import { OutboxStore } from './store.ts'

let store: Promise<OutboxStore> | null = null

export function outboxStore(): Promise<OutboxStore> {
  store ??= appDb().then((db) => new OutboxStore(db))
  return store
}
