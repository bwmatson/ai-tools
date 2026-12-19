/**
 * The little SQL surface the app's stores use, so they run on expo-sqlite on
 * the device and on node:sqlite in tests (see db/testDb.ts).
 */
export type SqlValue = string | number | null

export interface Db {
  exec(sql: string): Promise<void>
  run(sql: string, params?: SqlValue[]): Promise<void>
  all<T>(sql: string, params?: SqlValue[]): Promise<T[]>
  first<T>(sql: string, params?: SqlValue[]): Promise<T | null>
}

/**
 * Schema changes, in order. Each runs once: PRAGMA user_version counts the
 * ones applied. Append only; never edit one that has shipped.
 */
export const MIGRATIONS: string[] = [
  `CREATE TABLE events (
     id TEXT PRIMARY KEY,
     name TEXT NOT NULL UNIQUE COLLATE NOCASE,
     settings TEXT NOT NULL,
     created_at INTEGER NOT NULL,
     last_used_at INTEGER NOT NULL
   )`,
  `CREATE TABLE accounts (
     id TEXT PRIMARY KEY,
     name TEXT NOT NULL,
     settings TEXT NOT NULL,
     created_at INTEGER NOT NULL
   )`,
  // The email outbox. A row is removed only when it is sent or the operator deletes it.
  `CREATE TABLE outbox (
     id TEXT PRIMARY KEY,
     to_address TEXT NOT NULL,
     account_id TEXT NOT NULL,
     subject TEXT NOT NULL,
     body TEXT NOT NULL,
     file TEXT NOT NULL,
     status TEXT NOT NULL,
     attempts INTEGER NOT NULL,
     next_attempt_at INTEGER NOT NULL,
     error_kind TEXT,
     error_message TEXT,
     retried_for_version INTEGER,
     created_at INTEGER NOT NULL
   )`,
  // The guest session in progress, one per event, so a restart or reboot picks it up where it was.
  `CREATE TABLE sessions (
     id TEXT PRIMARY KEY,
     event_id TEXT NOT NULL UNIQUE,
     state TEXT NOT NULL,
     updated_at INTEGER NOT NULL
   )`,
]

export async function migrate(db: Db): Promise<void> {
  const row = await db.first<{ user_version: number }>('PRAGMA user_version')
  const applied = row?.user_version ?? 0
  for (let i = applied; i < MIGRATIONS.length; i++) {
    await db.exec(MIGRATIONS[i])
    await db.exec(`PRAGMA user_version = ${i + 1}`)
  }
}
