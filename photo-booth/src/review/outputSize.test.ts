import { describe, expect, it } from 'vitest'
import { MAX_OUTPUT_SIDE, outputSize } from './outputSize.ts'

describe('outputSize', () => {
  it('keeps a template’s own size when it fits', () => {
    expect(outputSize({ w: 1200, h: 1800 })).toEqual({ w: 1200, h: 1800, scale: 1 })
  })

  it('scales a large template so its long side is the cap', () => {
    const o = outputSize({ w: 6000, h: 9000 })
    expect(Math.max(o.w, o.h)).toBe(MAX_OUTPUT_SIDE)
    expect(o.w / o.h).toBeCloseTo(6000 / 9000, 2)
  })
})
