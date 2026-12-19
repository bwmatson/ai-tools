import type { Rect } from 'photo-core'

/** A template used before, with the frames it had when last used, so reopening it is instant. */
export interface RecentTemplate {
  id: string
  name: string
  blob: Blob
  rects: Rect[]
  templateOnTop: boolean
  usedAt: number
}

export const MAX_RECENT = 3

/** `item` becomes the most recent; the same template (same name and size) is replaced, not duplicated; only MAX_RECENT are kept. */
export function mergeRecent(list: RecentTemplate[], item: RecentTemplate): RecentTemplate[] {
  const others = list.filter((r) => !(r.name === item.name && r.blob.size === item.blob.size))
  return [item, ...others].sort((a, b) => b.usedAt - a.usedAt).slice(0, MAX_RECENT)
}

export function withoutRecent(list: RecentTemplate[], id: string): RecentTemplate[] {
  return list.filter((r) => r.id !== id)
}

const DB = 'photo-studio'
const STORE = 'recent-templates'

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1)
    request.onupgradeneeded = () => request.result.createObjectStore(STORE, { keyPath: 'id' })
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

function done(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error)
    tx.onabort = () => reject(tx.error)
  })
}

export async function loadRecent(): Promise<RecentTemplate[]> {
  const db = await open()
  const request = db.transaction(STORE).objectStore(STORE).getAll()
  const items = await new Promise<RecentTemplate[]>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result as RecentTemplate[])
    request.onerror = () => reject(request.error)
  })
  db.close()
  return items.sort((a, b) => b.usedAt - a.usedAt).slice(0, MAX_RECENT)
}

/** Stores `item` as the most recent and drops the template pushed out. Returns what is stored. */
export async function saveRecent(item: RecentTemplate): Promise<RecentTemplate[]> {
  const merged = mergeRecent(await loadRecent(), item)
  const db = await open()
  const tx = db.transaction(STORE, 'readwrite')
  const store = tx.objectStore(STORE)
  store.clear()
  for (const r of merged) store.put(r)
  await done(tx)
  db.close()
  return merged
}

/** Forgets one template. Returns what is stored afterwards. */
export async function deleteRecent(id: string): Promise<RecentTemplate[]> {
  const db = await open()
  const tx = db.transaction(STORE, 'readwrite')
  tx.objectStore(STORE).delete(id)
  await done(tx)
  db.close()
  return loadRecent()
}
