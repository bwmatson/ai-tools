import * as SecureStore from 'expo-secure-store'
import { appDb } from '../db/appDb.ts'
import { outboxStore } from '../outbox/outboxStore.ts'
import { AccountStore, type Secrets } from './store.ts'

const secureStore: Secrets = {
  set: (k, v) => SecureStore.setItemAsync(k, v),
  get: (k) => SecureStore.getItemAsync(k),
  delete: (k) => SecureStore.deleteItemAsync(k),
}

const newId = () => `acc-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`

let store: Promise<AccountStore> | null = null

/** The app's account store, opened once. An account can't be deleted while queued emails use it. */
export function accountStore(): Promise<AccountStore> {
  store ??= appDb().then((db) => new AccountStore(db, secureStore, newId, async (id) => (await outboxStore()).countForAccount(id)))
  return store
}
