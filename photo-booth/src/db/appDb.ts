import * as SQLite from 'expo-sqlite'
import { migrate, type Db } from './db.ts'

let opening: Promise<Db> | null = null

/** The app's database (photo-booth.db), migrated; opened once. */
export function appDb(): Promise<Db> {
  opening ??= (async () => {
    const sqlite = await SQLite.openDatabaseAsync('photo-booth.db')
    await sqlite.execAsync('PRAGMA journal_mode = WAL')
    const db: Db = {
      exec: (sql) => sqlite.execAsync(sql),
      run: async (sql, params = []) => {
        await sqlite.runAsync(sql, params)
      },
      all: (sql, params = []) => sqlite.getAllAsync(sql, params),
      first: (sql, params = []) => sqlite.getFirstAsync(sql, params),
    }
    await migrate(db)
    return db
  })()
  return opening
}
