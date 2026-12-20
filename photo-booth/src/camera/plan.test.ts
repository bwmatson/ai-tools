import { describe, expect, it } from 'vitest'
import { candidates, currentChoice, MAX_FAILURES, ratioOf, reducePlan, rememberedValue, startPlan } from './plan.ts'

// What the mirror's external camera lists (JPEG).
const MIRROR = ['640x480', '1024x576', '1280x720', '1920x1080', '2560x1440', '3840x2160']
// A phone: many sizes in several ratios.
const PHONE = ['4032x3024', '4000x2250', '2592x1944', '2048x1536', '1920x1080', '1440x1080', '1280x720', '640x480', '3024x3024', '4000x3000']

describe('ratioOf', () => {
  it('names the ratios the camera view accepts, in either orientation', () => {
    expect(ratioOf(1920, 1080)).toBe('16:9')
    expect(ratioOf(1080, 1920)).toBe('16:9')
    expect(ratioOf(640, 480)).toBe('4:3')
    expect(ratioOf(1000, 1000)).toBe('1:1')
    expect(ratioOf(3000, 2000)).toBeNull()
  })
})

describe('candidates', () => {
  it('leads with the camera’s native ratio, and lists every size', () => {
    const list = candidates(MIRROR)
    const stills = list.filter((c) => !c.screen && !c.raw)
    expect(stills.map((c) => c.size)).toEqual(['2560x1440', '1920x1080', '1280x720', '3840x2160', '1024x576', '640x480'])
    expect(stills.map((c) => c.ratio)).toEqual(['16:9', '16:9', '16:9', '16:9', '16:9', '4:3'])
  })

  it('ends with photographing the preview, run at about the screen’s size', () => {
    expect(candidates(MIRROR).at(-1)).toEqual({ size: '1920x1080', ratio: '16:9', screen: true })
  })

  it('tries the camera’s raw frames, at the first size, just before photographing the preview', () => {
    const list = candidates(MIRROR)
    expect(list.at(-2)).toEqual({ size: '2560x1440', ratio: '16:9', raw: true })
    expect(list.at(-1)?.screen).toBe(true)
  })

  it('can remember the raw choice', () => {
    const list = candidates(MIRROR, 'raw')
    expect(list[0]?.raw).toBe(true)
    expect(rememberedValue(list[0]!)).toBe('raw')
    expect(list).toHaveLength(candidates(MIRROR).length)
  })

  it('a camera that settled on the screen before raw frames existed tries raw first', () => {
    const list = candidates(MIRROR, 'screen')
    expect(list[0]?.raw).toBe(true)
    expect(list.at(-1)?.screen).toBe(true)
    expect(list).toHaveLength(candidates(MIRROR).length)
  })

  it('takes about 2048 px on a phone, not the biggest size', () => {
    const list = candidates(PHONE)
    expect(list[0]).toEqual({ size: '2048x1536', ratio: '4:3' })
    expect(new Set(list.map((c) => c.ratio))).toEqual(new Set(['4:3', '16:9', '1:1']))
    expect(list.filter((c) => !c.screen && !c.raw).at(-1)?.ratio).toBe('1:1')
    expect(list.find((c) => c.ratio === '16:9')?.size).toBe('4000x2250')
  })

  it('puts a size that worked before first', () => {
    expect(candidates(MIRROR, '3840x2160')[0]).toEqual({ size: '3840x2160', ratio: '16:9' })
  })

  it('ignores sizes it cannot name a ratio for, and empty lists', () => {
    expect(candidates(['3000x2000', 'nonsense'])).toEqual([])
    expect(candidates([])).toEqual([])
  })
})

describe('reducePlan', () => {
  const plan = startPlan(candidates(MIRROR))

  it('stays on a choice that works', () => {
    expect(reducePlan(reducePlan(plan, { type: 'failed' }), { type: 'worked' })).toEqual(plan)
  })

  it('moves to the next choice after repeated failures, and wraps round', () => {
    let p = plan
    for (let i = 0; i < MAX_FAILURES; i++) p = reducePlan(p, { type: 'failed' })
    expect(currentChoice(p)?.size).toBe('1920x1080')
    for (let i = 0; i < plan.list.length * MAX_FAILURES - MAX_FAILURES; i++) p = reducePlan(p, { type: 'failed' })
    expect(currentChoice(p)?.size).toBe('2560x1440')
  })

  it('moves on at once from a size that is unusable', () => {
    expect(currentChoice(reducePlan(plan, { type: 'unusable' }))?.size).toBe('1920x1080')
  })

  it('has nothing to switch to when there is one choice or none', () => {
    const one = startPlan([{ size: '1920x1080', ratio: '16:9' }])
    expect(reducePlan(reducePlan(one, { type: 'failed' }), { type: 'failed' }).index).toBe(0)
    expect(currentChoice(startPlan([]))).toBeUndefined()
  })
})
