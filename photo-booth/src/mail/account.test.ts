import { describe, expect, it } from 'vitest'
import { EMPTY_ACCOUNT, accountProblem, changesLogin, loginOf, withProvider, type AccountFields } from './account.ts'

const gmail: AccountFields = { ...EMPTY_ACCOUNT, name: 'Booth', address: 'booth@gmail.com' }

describe('accountProblem', () => {
  it('needs a name, an email address, a server and a password', () => {
    expect(accountProblem({ ...gmail, name: ' ' }, true)).toBe('name')
    expect(accountProblem({ ...gmail, address: 'booth@gmail' }, true)).toBe('address')
    expect(accountProblem({ ...gmail, host: '' }, true)).toBe('host')
    expect(accountProblem({ ...gmail, port: 70000 }, true)).toBe('port')
    expect(accountProblem(gmail, false)).toBe('password')
    expect(accountProblem(gmail, true)).toBeNull()
  })
})

describe('withProvider', () => {
  it('fills in a preset’s server, and Other keeps what was typed', () => {
    const outlook = withProvider(gmail, 'outlook')
    expect(outlook).toMatchObject({ host: 'smtp-mail.outlook.com', port: 587, security: 'starttls' })

    const other = withProvider({ ...outlook, host: 'mail.example.com' }, 'other')
    expect(other).toMatchObject({ provider: 'other', host: 'mail.example.com', port: 587 })
  })
})

describe('login', () => {
  it('is the address unless a username is given', () => {
    expect(loginOf(gmail)).toBe('booth@gmail.com')
    expect(loginOf({ ...gmail, username: 'booth' })).toBe('booth')
  })

  it('changes with the server or the login, not with the name', () => {
    expect(changesLogin(gmail, { ...gmail, name: 'Renamed' })).toBe(false)
    expect(changesLogin(gmail, { ...gmail, port: 587 })).toBe(true)
    expect(changesLogin(gmail, { ...gmail, address: 'other@gmail.com' })).toBe(true)
  })
})
