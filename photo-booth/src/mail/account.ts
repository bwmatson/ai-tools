/**
 * Sending accounts: who guests' emails come from. Saved once, reused by every
 * event. The password is never part of an account: it lives in secure storage
 * (store.ts) and the UI never reads it back.
 */
export type Provider = 'gmail' | 'outlook' | 'other'
export type Security = 'ssl' | 'starttls'

export interface ServerSettings {
  host: string
  port: number
  security: Security
}

export interface AccountFields extends ServerSettings {
  /** What the operator calls it, e.g. "Booth Gmail". */
  name: string
  /** The From address; also the login unless `username` differs. */
  address: string
  provider: Provider
  /** The login, when it isn't the address (some servers). Empty means the address. */
  username: string
}

export interface Account extends AccountFields {
  id: string
  createdAt: number
}

export const PRESETS: Record<Exclude<Provider, 'other'>, ServerSettings & { label: string; help: string }> = {
  gmail: {
    label: 'Gmail',
    host: 'smtp.gmail.com',
    port: 465,
    security: 'ssl',
    help: 'Use an app password, not your Google password: myaccount.google.com → Security → 2-Step Verification → App passwords.',
  },
  outlook: {
    label: 'Outlook',
    host: 'smtp-mail.outlook.com',
    port: 587,
    security: 'starttls',
    help: 'Use an app password if your Microsoft account has two-step verification. Microsoft may refuse password sign-in for SMTP; Gmail is the tested choice.',
  },
}

export const EMPTY_ACCOUNT: AccountFields = {
  name: '',
  address: '',
  provider: 'gmail',
  username: '',
  ...{ host: PRESETS.gmail.host, port: PRESETS.gmail.port, security: PRESETS.gmail.security },
}

/** The account with a provider's server filled in (Other keeps what was typed). */
export function withProvider(a: AccountFields, provider: Provider): AccountFields {
  if (provider === 'other') return { ...a, provider }
  const p = PRESETS[provider]
  return { ...a, provider, host: p.host, port: p.port, security: p.security }
}

export const loginOf = (a: AccountFields) => a.username.trim() || a.address.trim()

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function isEmail(s: string): boolean {
  return EMAIL.test(s.trim())
}

export type AccountProblem = 'name' | 'address' | 'host' | 'port' | 'password'

/** What's missing or wrong, or null. `hasPassword`: one was typed, or one is already saved. */
export function accountProblem(a: AccountFields, hasPassword: boolean): AccountProblem | null {
  if (!a.name.trim()) return 'name'
  if (!isEmail(a.address)) return 'address'
  if (!a.host.trim()) return 'host'
  if (!Number.isInteger(a.port) || a.port < 1 || a.port > 65535) return 'port'
  if (!hasPassword) return 'password'
  return null
}

/** Whether a change to these fields needs the login checked again (the outbox requeues on it, Step 7). */
export function changesLogin(before: AccountFields, after: AccountFields): boolean {
  return (
    before.host !== after.host ||
    before.port !== after.port ||
    before.security !== after.security ||
    loginOf(before) !== loginOf(after)
  )
}
