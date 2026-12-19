import { requireNativeModule } from 'expo'

/** How to reach and log in to an SMTP server. */
export interface Server {
  host: string
  port: number
  /** 'ssl': TLS from the start (port 465). 'starttls': upgraded after connecting (port 587). */
  security: 'ssl' | 'starttls'
  username: string
  password: string
  timeoutMs?: number
}

export interface Email {
  fromAddress: string
  fromName?: string
  to: string
  subject: string
  body: string
  /** A file:// image to attach. */
  attachment?: { uri: string; name: string; mimeType: string }
}

export type SmtpErrorKind = 'AUTH' | 'RECIPIENT' | 'REJECTED' | 'NETWORK'

interface SmtpNative {
  send(server: Server, email: Email): Promise<void>
  verify(server: Server): Promise<void>
}

const native = requireNativeModule<SmtpNative>('Smtp')

/** The kind of a failed send or verify (see SmtpModule.kt), from the error's code. */
export function errorKind(e: unknown): SmtpErrorKind {
  const code = (e as { code?: string } | null)?.code ?? ''
  const kind = code.replace(/^ERR_SMTP_/, '')
  return kind === 'AUTH' || kind === 'RECIPIENT' || kind === 'REJECTED' ? kind : 'NETWORK'
}

export const send = (server: Server, email: Email) => native.send(server, email)
export const verify = (server: Server) => native.verify(server)
