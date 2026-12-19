/**
 * The rules of photo-booth's email outbox, as pure functions over its rows.
 * The store (sqlite) and the sender (SMTP) live in the app; this decides what
 * is due, what a failure means, and how a fixed problem puts rows back in the
 * queue.
 *
 * A row is only ever removed by the app on a successful send or an explicit
 * delete: nothing here drops one.
 */

/**
 * Why a send failed, as the SMTP module reports it: the login was refused
 * (AUTH), the address was (RECIPIENT), the server refused the message itself,
 * e.g. as spam or too large (REJECTED), or the send didn't get through and may
 * on a later try (NETWORK: offline, timeouts, temporary 4xx replies).
 */
export type SendErrorKind = 'AUTH' | 'RECIPIENT' | 'REJECTED' | 'NETWORK'

/**
 * `waiting`: will be tried when due. `needs-attention`: a permanent failure
 * (AUTH, RECIPIENT, REJECTED); not retried until something is fixed.
 */
export type OutboxStatus = 'waiting' | 'needs-attention'

export interface OutboxItem {
  id: string
  to: string
  accountId: string
  subject: string
  body: string
  /** The composite image, in app storage. */
  file: string
  status: OutboxStatus
  attempts: number
  /** Epoch ms; a waiting row is due from then. */
  nextAttemptAt: number
  lastError: { kind: SendErrorKind; message: string } | null
  /** The app versionCode whose first launch already retried this row (see retryAfterUpdate). */
  retriedForVersion: number | null
  createdAt: number
}

export const BACKOFF_BASE_MS = 30_000
export const BACKOFF_MAX_MS = 30 * 60_000

/** Delay before the next try after `attempts` network failures: 30 s doubling, capped at 30 min. */
export function backoffMs(attempts: number): number {
  return Math.min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * 2 ** Math.max(0, attempts - 1))
}

export function isPermanent(kind: SendErrorKind): boolean {
  return kind !== 'NETWORK'
}

export function newItem(
  fields: Pick<OutboxItem, 'id' | 'to' | 'accountId' | 'subject' | 'body' | 'file'>,
  now: number,
): OutboxItem {
  return {
    ...fields,
    status: 'waiting',
    attempts: 0,
    nextAttemptAt: now,
    lastError: null,
    retriedForVersion: null,
    createdAt: now,
  }
}

/** Waiting rows whose time has come, oldest first. */
export function due(items: readonly OutboxItem[], now: number): OutboxItem[] {
  return items
    .filter((i) => i.status === 'waiting' && i.nextAttemptAt <= now)
    .sort((a, b) => a.createdAt - b.createdAt)
}

/** The row after a failed send: backed off for a network error, set aside for a permanent one. */
export function afterFailure(item: OutboxItem, kind: SendErrorKind, message: string, now: number): OutboxItem {
  const attempts = item.attempts + 1
  return isPermanent(kind)
    ? { ...item, attempts, status: 'needs-attention', lastError: { kind, message } }
    : { ...item, attempts, status: 'waiting', nextAttemptAt: now + backoffMs(attempts), lastError: { kind, message } }
}

/** Back in the queue, due now, with the error kept for the record until it sends. */
export function requeue(item: OutboxItem, now: number): OutboxItem {
  return { ...item, status: 'waiting', attempts: 0, nextAttemptAt: now }
}

/** The rows to requeue once an account's settings or password are fixed: its needs-attention rows. */
export function requeueForAccount(items: readonly OutboxItem[], accountId: string, now: number): OutboxItem[] {
  return items.filter((i) => i.status === 'needs-attention' && i.accountId === accountId).map((i) => requeue(i, now))
}

/** A row with a corrected recipient, requeued. */
export function withAddress(item: OutboxItem, to: string, now: number): OutboxItem {
  return requeue({ ...item, to: to.trim() }, now)
}

/** Every needs-attention row, requeued ("Retry all"). */
export function requeueAll(items: readonly OutboxItem[], now: number): OutboxItem[] {
  return items.filter((i) => i.status === 'needs-attention').map((i) => requeue(i, now))
}

/**
 * On the first launch of app version `versionCode`, needs-attention rows are
 * retried once, in case the update fixed what failed. A row retried for this
 * version that fails again stays set aside.
 */
export function retryAfterUpdate(items: readonly OutboxItem[], versionCode: number, now: number): OutboxItem[] {
  return items
    .filter((i) => i.status === 'needs-attention' && i.retriedForVersion !== versionCode)
    .map((i) => ({ ...requeue(i, now), retriedForVersion: versionCode }))
}

export interface OutboxSummary {
  waiting: number
  needsAttention: number
  /** Needs-attention AUTH rows per account: one notification each, not one per email. */
  authFailuresByAccount: Map<string, number>
}

export function summarize(items: readonly OutboxItem[]): OutboxSummary {
  const authFailuresByAccount = new Map<string, number>()
  let waiting = 0
  let needsAttention = 0
  for (const i of items) {
    if (i.status === 'waiting') waiting++
    else {
      needsAttention++
      if (i.lastError?.kind === 'AUTH') authFailuresByAccount.set(i.accountId, (authFailuresByAccount.get(i.accountId) ?? 0) + 1)
    }
  }
  return { waiting, needsAttention, authFailuresByAccount }
}
