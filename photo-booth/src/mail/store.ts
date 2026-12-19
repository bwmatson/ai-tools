/**
 * Saved sending accounts: their settings in the `accounts` table, each
 * password in secure storage (Android Keystore) under the account's id. The
 * password goes in and is read back only to log in; the UI never sees it.
 */
import type { Db } from '../db/db.ts'
import type { Account, AccountFields } from './account.ts'

export interface Secrets {
  set(key: string, value: string): Promise<void>
  get(key: string): Promise<string | null>
  delete(key: string): Promise<void>
}

/** Counts what still uses an account (queued emails, Step 7), so it isn't deleted from under them. */
export type UsageCheck = (accountId: string) => Promise<number>

interface Row {
  id: string
  name: string
  settings: string
  created_at: number
}

const secretKey = (id: string) => `smtp-password.${id}`

function fromRow(row: Row): Account {
  return { ...(JSON.parse(row.settings) as AccountFields), name: row.name, id: row.id, createdAt: row.created_at }
}

export class AccountInUseError extends Error {}

export class AccountStore {
  constructor(
    private readonly db: Db,
    private readonly secrets: Secrets,
    private readonly newId: () => string,
    private readonly usage: UsageCheck = async () => 0,
  ) {}

  async list(): Promise<Account[]> {
    return (await this.db.all<Row>('SELECT * FROM accounts ORDER BY name COLLATE NOCASE')).map(fromRow)
  }

  async get(id: string): Promise<Account | null> {
    const row = await this.db.first<Row>('SELECT * FROM accounts WHERE id = ?', [id])
    return row ? fromRow(row) : null
  }

  /**
   * Adds an account (`id` null; a password is required) or updates one. For an
   * update, a password replaces the saved one; null keeps it.
   */
  async save(id: string | null, fields: AccountFields, password: string | null, now: number): Promise<Account> {
    const { name, ...rest } = { ...fields, name: fields.name.trim(), address: fields.address.trim() }
    const settings = JSON.stringify(rest)
    if (id === null) {
      if (!password) throw new Error('A new account needs its password')
      id = this.newId()
      await this.secrets.set(secretKey(id), password)
      await this.db.run('INSERT INTO accounts (id, name, settings, created_at) VALUES (?, ?, ?, ?)', [id, name, settings, now])
    } else {
      if (!(await this.get(id))) throw new Error('No such account')
      if (password) await this.secrets.set(secretKey(id), password)
      await this.db.run('UPDATE accounts SET name = ?, settings = ? WHERE id = ?', [name, settings, id])
    }
    return (await this.get(id))!
  }

  /** The saved password, for logging in. */
  password(id: string): Promise<string | null> {
    return this.secrets.get(secretKey(id))
  }

  /** Deletes an account and its password; refused while queued emails still use it. */
  async delete(id: string): Promise<void> {
    const n = await this.usage(id)
    if (n > 0) throw new AccountInUseError(`${n} queued email${n === 1 ? ' uses' : 's use'} this account`)
    await this.db.run('DELETE FROM accounts WHERE id = ?', [id])
    await this.secrets.delete(secretKey(id))
  }
}
