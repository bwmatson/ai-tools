import { describe, expect, it } from 'vitest'
import {
  BACKOFF_MAX_MS,
  afterFailure,
  backoffMs,
  due,
  newItem,
  requeueAll,
  requeueForAccount,
  retryAfterUpdate,
  summarize,
  withAddress,
  type OutboxItem,
} from './outbox.ts'

const T0 = 1_000_000
const item = (id: string, accountId = 'acc1', at = T0): OutboxItem =>
  newItem({ id, to: `${id}@example.com`, accountId, subject: 's', body: 'b', file: `${id}.jpg` }, at)

describe('backoff', () => {
  it('doubles from 30 s and stops at 30 min', () => {
    expect([1, 2, 3].map(backoffMs)).toEqual([30_000, 60_000, 120_000])
    expect(backoffMs(20)).toBe(BACKOFF_MAX_MS)
  })

  it('applies to network errors: the row waits and comes due later', () => {
    const failed = afterFailure(item('a'), 'NETWORK', 'offline', T0)

    expect(failed.status).toBe('waiting')
    expect(due([failed], T0 + 29_999)).toEqual([])
    expect(due([failed], T0 + 30_000)).toEqual([failed])
  })
})

describe('permanent failures', () => {
  it.each(['AUTH', 'RECIPIENT', 'REJECTED'] as const)('%s sets the row aside, and it is never due on its own', (kind) => {
    const failed = afterFailure(item('a'), kind, 'nope', T0)

    expect(failed.status).toBe('needs-attention')
    expect(failed.lastError).toEqual({ kind, message: 'nope' })
    expect(due([failed], T0 + 10 * BACKOFF_MAX_MS)).toEqual([])
  })
})

describe('resolving', () => {
  const rows = [
    afterFailure(item('a', 'acc1'), 'AUTH', 'login', T0),
    afterFailure(item('b', 'acc1'), 'AUTH', 'login', T0),
    afterFailure(item('c', 'acc2'), 'AUTH', 'login', T0),
    afterFailure(item('d', 'acc1'), 'RECIPIENT', 'no such user', T0),
    item('e', 'acc1'),
  ]

  it('fixing an account requeues only its needs-attention rows', () => {
    const out = requeueForAccount(rows, 'acc1', T0 + 5)

    expect(out.map((i) => i.id)).toEqual(['a', 'b', 'd'])
    expect(out.every((i) => i.status === 'waiting' && i.nextAttemptAt === T0 + 5)).toBe(true)
  })

  it('correcting an address requeues that row with the new address', () => {
    const out = withAddress(rows[3], ' fixed@example.com ', T0 + 5)

    expect(out).toMatchObject({ id: 'd', to: 'fixed@example.com', status: 'waiting', attempts: 0 })
  })

  it('retry all requeues every needs-attention row', () => {
    expect(requeueAll(rows, T0).map((i) => i.id)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('a new app version retries needs-attention rows exactly once', () => {
    const first = retryAfterUpdate(rows, 7, T0)
    expect(first.map((i) => i.id)).toEqual(['a', 'b', 'c', 'd'])

    const failedAgain = first.map((i) => afterFailure(i, 'AUTH', 'still wrong', T0))
    expect(retryAfterUpdate(failedAgain, 7, T0)).toEqual([])
    expect(retryAfterUpdate(failedAgain, 8, T0)).toHaveLength(4)
  })
})

describe('summarize', () => {
  it('counts waiting and needs-attention rows and groups login failures by account', () => {
    const s = summarize([
      afterFailure(item('a', 'acc1'), 'AUTH', '', T0),
      afterFailure(item('b', 'acc1'), 'AUTH', '', T0),
      afterFailure(item('c', 'acc1'), 'RECIPIENT', '', T0),
      item('d'),
    ])

    expect(s.waiting).toBe(1)
    expect(s.needsAttention).toBe(3)
    expect([...s.authFailuresByAccount]).toEqual([['acc1', 2]])
  })
})
