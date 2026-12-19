import { newItem, type OutboxItem, type SendErrorKind } from 'photo-core'
import { beforeEach, describe, expect, it } from 'vitest'
import { testDb } from '../db/testDb.ts'
import { EMPTY_ACCOUNT, type Account } from '../mail/account.ts'
import { Flusher, flushOutbox, type SenderDeps } from './sender.ts'
import { OutboxStore } from './store.ts'

const T0 = 1_000_000
const account: Account = { ...EMPTY_ACCOUNT, id: 'acc1', name: 'Booth', address: 'booth@gmail.com', createdAt: 0 }
const item = (id: string, over: Partial<OutboxItem> = {}): OutboxItem => ({
  ...newItem({ id, to: `${id}@example.com`, accountId: 'acc1', subject: 's', body: 'b', file: `file:///outbox/${id}.jpg` }, T0),
  ...over,
})

let store: OutboxStore
let sentTo: string[]
let deleted: string[]
let now: number
let outcome: (i: OutboxItem) => Error | null
let hasAccount: boolean
let hasPassword: boolean

const deps = (): SenderDeps => ({
  store,
  accounts: { get: async () => (hasAccount ? account : null), password: async () => (hasPassword ? 'pw' : null) },
  send: async (_a, _p, i) => {
    const err = outcome(i)
    if (err) throw err
    sentTo.push(i.to)
  },
  classify: (e) => ({ kind: (e as Error & { kind: SendErrorKind }).kind, message: (e as Error).message }),
  deleteFile: (uri) => void deleted.push(uri),
  now: () => now,
})

const failing = (kind: SendErrorKind, message: string = kind) => () => Object.assign(new Error(message), { kind })

beforeEach(async () => {
  store = new OutboxStore(await testDb())
  sentTo = []
  deleted = []
  now = T0
  outcome = () => null
  hasAccount = true
  hasPassword = true
})

describe('OutboxStore', () => {
  it('round-trips a row, including its error', async () => {
    const failed = { ...item('a'), status: 'needs-attention' as const, attempts: 2, lastError: { kind: 'AUTH' as const, message: 'bad login' }, retriedForVersion: 3 }
    await store.insert(failed)
    expect(await store.get('a')).toEqual(failed)
  })

  it('lists oldest first and counts rows per account', async () => {
    await store.insert(item('b', { createdAt: T0 + 5 }))
    await store.insert(item('a', { createdAt: T0 }))
    await store.insert(item('c', { accountId: 'other' }))
    expect((await store.list()).map((i) => i.id)).toEqual(['a', 'c', 'b'])
    expect(await store.countForAccount('acc1')).toBe(2)
  })
})

describe('flushOutbox', () => {
  it('sends a due row, then removes the row and its picture', async () => {
    await store.insert(item('a'))
    const r = await flushOutbox(deps())
    expect(sentTo).toEqual(['a@example.com'])
    expect(r.sent).toHaveLength(1)
    expect(await store.list()).toEqual([])
    expect(deleted).toEqual(['file:///outbox/a.jpg'])
  })

  it('leaves rows that are not due yet', async () => {
    await store.insert(item('a', { nextAttemptAt: T0 + 60_000 }))
    await flushOutbox(deps())
    expect(sentTo).toEqual([])
    expect(await store.list()).toHaveLength(1)
  })

  it('backs off a network failure and keeps the row and its picture', async () => {
    await store.insert(item('a'))
    outcome = failing('NETWORK', 'offline')
    await flushOutbox(deps())

    const row = (await store.get('a'))!
    expect(row).toMatchObject({ status: 'waiting', attempts: 1, nextAttemptAt: T0 + 30_000, lastError: { kind: 'NETWORK', message: 'offline' } })
    expect(deleted).toEqual([])

    // Not due again until the backoff has passed; then it goes out and clears.
    outcome = () => null
    await flushOutbox(deps())
    expect(sentTo).toEqual([])
    now = T0 + 30_000
    await flushOutbox(deps())
    expect(sentTo).toEqual(['a@example.com'])
  })

  it.each(['AUTH', 'RECIPIENT', 'REJECTED'] as const)('sets a %s failure aside and does not retry it on its own', async (kind) => {
    await store.insert(item('a'))
    outcome = failing(kind)
    await flushOutbox(deps())
    expect((await store.get('a'))!.status).toBe('needs-attention')

    outcome = () => null
    now = T0 + 24 * 3600_000
    await flushOutbox(deps())
    expect(sentTo).toEqual([])
    expect(await store.get('a')).not.toBeNull()
  })

  it('one bad row does not stop the others, and a wrong address does not block a good one', async () => {
    await store.insert(item('a', { createdAt: T0 }))
    await store.insert(item('b', { createdAt: T0 + 1 }))
    outcome = (i) => (i.id === 'a' ? failing('RECIPIENT')() : null)
    const r = await flushOutbox(deps())
    expect(sentTo).toEqual(['b@example.com'])
    expect(r.failed.map((i) => i.id)).toEqual(['a'])
  })

  it('sets a row aside when its account was deleted or lost its password, keeping it', async () => {
    await store.insert(item('a'))
    hasAccount = false
    await flushOutbox(deps())
    expect((await store.get('a'))).toMatchObject({ status: 'needs-attention', lastError: { kind: 'AUTH' } })

    hasAccount = true
    hasPassword = false
    await store.save({ ...(await store.get('a'))!, status: 'waiting' })
    await flushOutbox(deps())
    expect((await store.get('a'))!.lastError?.message).toMatch(/password/)
  })
})

describe('Flusher', () => {
  it('runs one flush at a time and once more if a trigger arrived meanwhile', async () => {
    await store.insert(item('a'))
    let release!: () => void
    const gate = new Promise<void>((r) => (release = r))
    let calls = 0
    const d = deps()
    const flusher = new Flusher(() => ({
      ...d,
      send: async (a, p, i) => {
        calls++
        if (calls === 1) await gate
        return d.send(a, p, i)
      },
    }))

    const first = flusher.flush()
    await store.insert(item('b', { createdAt: T0 + 1 }))
    const second = flusher.flush() // arrives while the first is waiting on the gate
    expect(second).toBe(first)
    release()
    const r = await first
    expect(r.sent.map((i) => i.id).sort()).toEqual(['a', 'b'])
  })
})
