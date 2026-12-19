/**
 * Sends the outbox's due rows, one at a time, and applies photo-core's rules
 * to each outcome. Everything it touches (SMTP, accounts, files, the clock) is
 * passed in, so the rules are tested here without a device.
 *
 * Only a successful send removes a row (and its picture); a failure keeps it,
 * backed off or set aside.
 */
import { afterFailure, due, type OutboxItem, type SendErrorKind } from 'photo-core'
import type { Account } from '../mail/account.ts'
import type { OutboxStore } from './store.ts'

export interface SenderDeps {
  store: OutboxStore
  accounts: {
    get(id: string): Promise<Account | null>
    password(id: string): Promise<string | null>
  }
  /** Sends one email; rejects on failure. */
  send(account: Account, password: string, item: OutboxItem): Promise<void>
  /** What kind of failure an error from `send` was, and its text. */
  classify(e: unknown): { kind: SendErrorKind; message: string }
  deleteFile(uri: string): void
  now(): number
}

export interface FlushResult {
  sent: OutboxItem[]
  /** Rows that failed this time (backed off or set aside), as they are now. */
  failed: OutboxItem[]
}

async function attempt(d: SenderDeps, item: OutboxItem): Promise<void> {
  const account = await d.accounts.get(item.accountId)
  if (!account) throw new AccountProblem('The sending account was deleted.')
  const password = await d.accounts.password(item.accountId)
  if (!password) throw new AccountProblem('The account has no saved password.')
  await d.send(account, password, item)
}

class AccountProblem extends Error {}

export async function flushOutbox(d: SenderDeps): Promise<FlushResult> {
  const result: FlushResult = { sent: [], failed: [] }
  for (const item of due(await d.store.list(), d.now())) {
    try {
      await attempt(d, item)
      await d.store.delete(item.id)
      d.deleteFile(item.file)
      result.sent.push(item)
    } catch (e) {
      const { kind, message } = e instanceof AccountProblem ? { kind: 'AUTH' as const, message: e.message } : d.classify(e)
      const failed = afterFailure(item, kind, message, d.now())
      await d.store.save(failed)
      result.failed.push(failed)
    }
  }
  return result
}

/** Runs flushes one at a time: a trigger that fires during a flush waits for it, then runs once more. */
export class Flusher {
  private running: Promise<FlushResult> | null = null
  private again = false

  constructor(private readonly deps: () => SenderDeps) {}

  flush(): Promise<FlushResult> {
    if (this.running) {
      this.again = true
      return this.running
    }
    const run = async (): Promise<FlushResult> => {
      const total: FlushResult = { sent: [], failed: [] }
      try {
        do {
          this.again = false
          const r = await flushOutbox(this.deps())
          total.sent.push(...r.sent)
          total.failed.push(...r.failed)
        } while (this.again)
      } finally {
        this.running = null
      }
      return total
    }
    this.running = run()
    return this.running
  }
}
