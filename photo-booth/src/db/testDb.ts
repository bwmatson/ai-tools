/// <reference types="node" />
// A Db over node:sqlite, so tests run the stores' real SQL. Tests only.
import { DatabaseSync } from 'node:sqlite'
import { migrate, type Db } from './db.ts'

export async function testDb(): Promise<Db> {
  const sqlite = new DatabaseSync(':memory:')
  const db: Db = {
    exec: async (sql) => sqlite.exec(sql),
    run: async (sql, params = []) => {
      sqlite.prepare(sql).run(...params)
    },
    all: async <T,>(sql: string, params: (string | number | null)[] = []) => sqlite.prepare(sql).all(...params) as T[],
    first: async <T,>(sql: string, params: (string | number | null)[] = []) =>
      (sqlite.prepare(sql).get(...params) as T | undefined) ?? null,
  }
  await migrate(db)
  return db
}
