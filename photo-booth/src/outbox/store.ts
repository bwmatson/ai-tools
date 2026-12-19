import type { OutboxItem, SendErrorKind } from 'photo-core'
import type { Db } from '../db/db.ts'

interface Row {
  id: string
  to_address: string
  account_id: string
  subject: string
  body: string
  file: string
  status: OutboxItem['status']
  attempts: number
  next_attempt_at: number
  error_kind: SendErrorKind | null
  error_message: string | null
  retried_for_version: number | null
  created_at: number
}

const toItem = (r: Row): OutboxItem => ({
  id: r.id,
  to: r.to_address,
  accountId: r.account_id,
  subject: r.subject,
  body: r.body,
  file: r.file,
  status: r.status,
  attempts: r.attempts,
  nextAttemptAt: r.next_attempt_at,
  lastError: r.error_kind ? { kind: r.error_kind, message: r.error_message ?? '' } : null,
  retriedForVersion: r.retried_for_version,
  createdAt: r.created_at,
})

/** The outbox rows in sqlite. The rules about them live in photo-core's outbox.ts. */
export class OutboxStore {
  constructor(private readonly db: Db) {}

  async list(): Promise<OutboxItem[]> {
    return (await this.db.all<Row>('SELECT * FROM outbox ORDER BY created_at, id')).map(toItem)
  }

  async get(id: string): Promise<OutboxItem | null> {
    const r = await this.db.first<Row>('SELECT * FROM outbox WHERE id = ?', [id])
    return r ? toItem(r) : null
  }

  async insert(i: OutboxItem): Promise<void> {
    await this.db.run(
      `INSERT INTO outbox (id, to_address, account_id, subject, body, file, status, attempts, next_attempt_at,
                           error_kind, error_message, retried_for_version, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      [i.id, i.to, i.accountId, i.subject, i.body, i.file, i.status, i.attempts, i.nextAttemptAt, i.lastError?.kind ?? null, i.lastError?.message ?? null, i.retriedForVersion, i.createdAt],
    )
  }

  /** Writes a changed row back; every field but the id and the creation time may change. */
  async save(i: OutboxItem): Promise<void> {
    await this.db.run(
      `UPDATE outbox SET to_address = ?, status = ?, attempts = ?, next_attempt_at = ?,
                         error_kind = ?, error_message = ?, retried_for_version = ?
       WHERE id = ?`,
      [i.to, i.status, i.attempts, i.nextAttemptAt, i.lastError?.kind ?? null, i.lastError?.message ?? null, i.retriedForVersion, i.id],
    )
  }

  async saveAll(items: readonly OutboxItem[]): Promise<void> {
    for (const i of items) await this.save(i)
  }

  async delete(id: string): Promise<void> {
    await this.db.run('DELETE FROM outbox WHERE id = ?', [id])
  }

  /** How many rows use an account, sent or not: an account can't be deleted while this is above 0. */
  async countForAccount(accountId: string): Promise<number> {
    return (await this.db.first<{ n: number }>('SELECT COUNT(*) AS n FROM outbox WHERE account_id = ?', [accountId]))?.n ?? 0
  }
}
