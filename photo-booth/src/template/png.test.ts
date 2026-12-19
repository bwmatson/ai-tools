import { describe, expect, it } from 'vitest'
import { isPng } from './png.ts'

describe('isPng', () => {
  it('knows a PNG by its signature, not its name', () => {
    expect(isPng(new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0]))).toBe(true)
    expect(isPng(new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 0, 0, 0]))).toBe(false) // JPEG
    expect(isPng(new Uint8Array([0x89, 0x50]))).toBe(false)
  })
})
