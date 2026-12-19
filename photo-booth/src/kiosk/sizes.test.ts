import { describe, expect, it } from 'vitest'
import { BASELINE, MIN_TARGET_DP, kioskSizes } from './sizes.ts'

describe('kioskSizes', () => {
  it('is the phone baseline on the S24', () => {
    const s = kioskSizes(BASELINE)

    expect(s.scale).toBe(1)
    expect(s.text).toBe(18)
    expect(s.countdown).toBe(234) // 30% of 780
  })

  it('grows for the mirror, whatever density it reports', () => {
    // 1080 × 1920 px at 160 dpi (1 px = 1 dp) and at 240 dpi (720 × 1280 dp).
    for (const window of [{ width: 1080, height: 1920 }, { width: 720, height: 1280 }]) {
      const s = kioskSizes(window)
      expect(s.scale).toBeGreaterThan(1.5)
      expect(s.countdown).toBe(Math.round(window.height * 0.3))
      expect(s.primary).toBeGreaterThanOrEqual(window.height * 0.09 - 1)
    }
  })

  it('never makes a touch target smaller than 48 dp', () => {
    const s = kioskSizes({ width: 200, height: 300 })

    expect(s.target).toBe(MIN_TARGET_DP)
    expect(s.primary).toBeGreaterThanOrEqual(MIN_TARGET_DP)
  })

  it('scales by the tighter dimension, so a short wide window does not overflow', () => {
    expect(kioskSizes({ width: 720, height: 780 }).scale).toBe(1)
  })
})
