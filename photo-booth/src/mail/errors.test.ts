import { describe, expect, it } from 'vitest'
import { errorDetail } from './errors.ts'

describe('errorDetail', () => {
  it('keeps only the cause of an Expo-wrapped error', () => {
    const e = new Error("Call to function 'Smtp.send' has been rejected.\n→ Caused by: AuthenticationFailedException: 535 5.7.8 bad")
    expect(errorDetail(e)).toBe('AuthenticationFailedException: 535 5.7.8 bad')
  })

  it('passes other errors through', () => {
    expect(errorDetail(new Error('boom'))).toBe('boom')
    expect(errorDetail('plain')).toBe('plain')
  })
})
