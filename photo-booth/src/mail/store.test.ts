import { beforeEach, describe, expect, it } from 'vitest'
import type { Db } from '../db/db.ts'
import { testDb } from '../db/testDb.ts'
import { EMPTY_ACCOUNT, type AccountFields } from './account.ts'
import { AccountInUseError, AccountStore, type Secrets } from './store.ts'

class FakeSecrets implements Secrets {
  values = new Map<string, string>()
  async set(k: string, v: string) {
    this.values.set(k, v)
  }
  async get(k: string) {
    return this.values.get(k) ?? null
  }
  async delete(k: string) {
    this.values.delete(k)
  }
}

const booth: AccountFields = { ...EMPTY_ACCOUNT, name: 'Booth Gmail', address: 'booth@gmail.com' }
let db: Db
let secrets: FakeSecrets
let store: AccountStore
let queued: Map<string, number>

beforeEach(async () => {
  db = await testDb()
  secrets = new FakeSecrets()
  queued = new Map()
  let n = 0
  store = new AccountStore(db, secrets, () => `acc${++n}`, async (id) => queued.get(id) ?? 0)
})

describe('AccountStore', () => {
  it('saves the settings in the database and the password only in secure storage', async () => {
    const saved = await store.save(null, booth, 'abcd efgh ijkl mnop', 1)

    expect(saved).toMatchObject({ id: 'acc1', name: 'Booth Gmail', address: 'booth@gmail.com', host: 'smtp.gmail.com' })
    expect(await store.password('acc1')).toBe('abcd efgh ijkl mnop')
    const rows = await db.all<Record<string, unknown>>('SELECT * FROM accounts')
    expect(JSON.stringify(rows)).not.toContain('abcd efgh')
    expect(JSON.stringify(saved)).not.toContain('abcd efgh')
  })

  it('needs a password for a new account', async () => {
    await expect(store.save(null, booth, null, 1)).rejects.toThrow(/password/)
  })

  it('keeps the saved password when an edit gives none, and replaces it when one is given', async () => {
    await store.save(null, booth, 'first', 1)

    await store.save('acc1', { ...booth, name: 'Renamed' }, null, 2)
    expect(await store.password('acc1')).toBe('first')
    expect((await store.get('acc1'))?.name).toBe('Renamed')

    await store.save('acc1', booth, 'second', 3)
    expect(await store.password('acc1')).toBe('second')
  })

  it('deletes an account and its password', async () => {
    await store.save(null, booth, 'pw', 1)

    await store.delete('acc1')

    expect(await store.list()).toEqual([])
    expect(secrets.values.size).toBe(0)
  })

  it('refuses to delete an account queued emails still use', async () => {
    await store.save(null, booth, 'pw', 1)
    queued.set('acc1', 2)

    await expect(store.delete('acc1')).rejects.toBeInstanceOf(AccountInUseError)
    expect(await store.list()).toHaveLength(1)
  })
})
