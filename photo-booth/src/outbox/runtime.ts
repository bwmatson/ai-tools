/**
 * The outbox at run time: sending, the notifications that go with it, and
 * what puts a row back in the queue. Rules are photo-core's (outbox.ts), the
 * flush is sender.ts; this connects them to SMTP, the network and the user.
 */
import NetInfo from '@react-native-community/netinfo'
import * as Application from 'expo-application'
import { File } from 'expo-file-system'
import { newItem, requeueAll, requeueForAccount, retryAfterUpdate, summarize, withAddress, type OutboxItem } from 'photo-core'
import * as Smtp from '../../modules/smtp'
import { accountStore } from '../mail/accountStore.ts'
import { errorDetail } from '../mail/errors.ts'
import { serverFor } from '../mail/mailer.ts'
import { notifyAuth, notifyQueued, notifySent } from './notify.ts'
import { Flusher, type FlushResult, type SenderDeps } from './sender.ts'
import { outboxStore } from './outboxStore.ts'

const listeners = new Set<() => void>()

/** Calls back whenever the outbox's rows may have changed (for the badge and the outbox screen). */
export function onOutboxChange(cb: () => void): () => void {
  listeners.add(cb)
  return () => void listeners.delete(cb)
}
const changed = () => listeners.forEach((cb) => cb())

async function deps(): Promise<SenderDeps> {
  const [store, accounts] = await Promise.all([outboxStore(), accountStore()])
  return {
    store,
    accounts,
    send: (account, password, item) =>
      Smtp.send(serverFor(account, password), {
        fromAddress: account.address,
        fromName: account.name,
        to: item.to,
        subject: item.subject,
        body: item.body,
        attachment: { uri: item.file, name: 'photos.jpg', mimeType: 'image/jpeg' },
      }),
    classify: (e) => ({ kind: Smtp.errorKind(e), message: errorDetail(e) }),
    deleteFile: (uri) => {
      try {
        const f = new File(uri)
        if (f.exists) f.delete()
      } catch {
        // A picture left behind is harmless; the row is what matters.
      }
    },
    now: Date.now,
  }
}

// One flusher for the whole app, so a trigger during a flush waits for it instead of sending the same row twice.
let current: SenderDeps | null = null
const flusher = new Flusher(() => current!)

export async function isOnline(): Promise<boolean> {
  const s = await NetInfo.fetch()
  return s.isConnected !== false && s.isInternetReachable !== false
}

/**
 * Sends what's due, if the device is online, and notifies about what happened.
 * Never throws: a failed send is a row's state, not an error.
 */
export async function flushNow(): Promise<FlushResult> {
  const empty: FlushResult = { sent: [], failed: [] }
  try {
    if (!(await isOnline())) return empty
    current = await deps()
    const result = await flusher.flush()
    for (const i of result.sent) void notifySent(i.to)
    if (result.failed.some((i) => i.lastError?.kind === 'AUTH')) await notifyAuthFailures()
    return result
  } catch {
    return empty
  } finally {
    changed()
  }
}

async function notifyAuthFailures(): Promise<void> {
  const [items, accounts] = await Promise.all([outboxStore().then((s) => s.list()), accountStore()])
  for (const [accountId, count] of summarize(items).authFailuresByAccount) {
    const account = await accounts.get(accountId)
    void notifyAuth(account?.name ?? 'Account', count)
  }
}

export type SendOutcome = 'sent' | 'queued' | 'attention'

/**
 * Puts a guest's picture in the outbox and tries to send it at once. The guest
 * is never told about a failure: 'queued' and 'attention' both read as "saved,
 * will be sent"; the operator sees the difference in the outbox.
 */
export async function enqueueAndSend(fields: Pick<OutboxItem, 'id' | 'to' | 'accountId' | 'subject' | 'body' | 'file'>): Promise<SendOutcome> {
  const store = await outboxStore()
  await store.insert(newItem(fields, Date.now()))
  changed()
  const result = await flushNow()
  if (result.sent.some((i) => i.id === fields.id)) return 'sent'
  const row = await store.get(fields.id)
  if (row?.status === 'needs-attention') return 'attention'
  void notifyQueued(summarize(await store.list()).waiting)
  return 'queued'
}

export async function retryAll(): Promise<void> {
  const store = await outboxStore()
  await store.saveAll(requeueAll(await store.list(), Date.now()))
  changed()
  await flushNow()
}

/** An account's login was fixed: its needs-attention rows go back in the queue. */
export async function requeueAccount(accountId: string): Promise<void> {
  const store = await outboxStore()
  await store.saveAll(requeueForAccount(await store.list(), accountId, Date.now()))
  changed()
  await flushNow()
}

export async function correctAddress(id: string, to: string): Promise<void> {
  const store = await outboxStore()
  const item = await store.get(id)
  if (!item) return
  await store.save(withAddress(item, to, Date.now()))
  changed()
  await flushNow()
}

export async function deleteItem(id: string): Promise<void> {
  const store = await outboxStore()
  const item = await store.get(id)
  await store.delete(id)
  if (item) (await deps()).deleteFile(item.file)
  changed()
}

/** On the first launch of a new app version, needs-attention rows get one more try. */
export async function retryOnceAfterUpdate(): Promise<void> {
  const versionCode = Number.parseInt(Application.nativeBuildVersion ?? '', 10)
  if (!Number.isFinite(versionCode)) return
  const store = await outboxStore()
  const rows = retryAfterUpdate(await store.list(), versionCode, Date.now())
  if (rows.length) {
    await store.saveAll(rows)
    changed()
  }
}
