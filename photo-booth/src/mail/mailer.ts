import * as Smtp from '../../modules/smtp'
import { loginOf, type AccountFields } from './account.ts'
import { errorDetail } from './errors.ts'

export function serverFor(a: AccountFields, password: string): Smtp.Server {
  return { host: a.host.trim(), port: a.port, security: a.security, username: loginOf(a), password }
}

export interface TestResult {
  ok: boolean
  message: string
}

const ADVICE: Record<Smtp.SmtpErrorKind, string> = {
  AUTH: 'The server refused the login. Check the address and the app password.',
  RECIPIENT: 'The server refused the address.',
  REJECTED: 'The server refused the message.',
  NETWORK: 'Could not reach the server. Check the Wi-Fi and the server settings.',
}

/** Sends a test email from the account to itself; says what went wrong if it fails. */
export async function sendTest(a: AccountFields, password: string): Promise<TestResult> {
  try {
    await Smtp.send(serverFor(a, password), {
      fromAddress: a.address.trim(),
      fromName: 'Photo Booth',
      to: a.address.trim(),
      subject: 'Photo Booth test email',
      body: `This account is set up to send Photo Booth's emails.\n\n${a.name.trim()} · ${a.host}:${a.port}`,
    })
    return { ok: true, message: `Sent to ${a.address.trim()}` }
  } catch (e) {
    return { ok: false, message: `${ADVICE[Smtp.errorKind(e)]} (${errorDetail(e)})` }
  }
}

/** Logs in to the account's server without sending anything: true if the login works. */
export async function verifyLogin(a: AccountFields, password: string): Promise<boolean> {
  try {
    await Smtp.verify(serverFor(a, password))
    return true
  } catch {
    return false
  }
}
