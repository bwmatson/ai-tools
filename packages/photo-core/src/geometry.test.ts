import { describe, expect, it } from 'vitest'
import { MAX_ZOOM, centered, clampPlacement, coverScale, pan, zoomAt } from './geometry.ts'

const tpl = { w: 1200, h: 800 }
// 600x400 template pixels, in the middle of the template.
const frame = { x: 0.25, y: 0.25, w: 0.5, h: 0.5 }
const landscape = { w: 1600, h: 1000 }
const portrait = { w: 1000, h: 1500 }

function covers(p: { zoom: number; px: number; py: number }, photo: { w: number; h: number }) {
  const s = coverScale(frame, photo, tpl) * p.zoom
  return p.px <= 1e-9 && p.py <= 1e-9 && p.px + photo.w * s >= 600 - 1e-9 && p.py + photo.h * s >= 400 - 1e-9
}

describe('coverScale', () => {
  it('is the larger of the two axis ratios, so the photo fills the frame', () => {
    expect(coverScale(frame, landscape, tpl)).toBeCloseTo(0.4) // height-bound: 400/1000
    expect(coverScale(frame, portrait, tpl)).toBeCloseTo(0.6) // width-bound: 600/1000
  })
})

describe('centered', () => {
  it('covers the frame at zoom 1 and is centred on the overflowing axis', () => {
    const p = centered(frame, landscape, tpl)

    expect(p.zoom).toBe(1)
    expect(covers(p, landscape)).toBe(true)
    expect(p.py).toBeCloseTo(0) // height fits exactly
    expect(p.px).toBeCloseTo((600 - 1600 * 0.4) / 2)
  })
})

describe('clampPlacement', () => {
  it.each([landscape, portrait])('never lets the photo leave the frame', (photo) => {
    for (const [px, py] of [[500, 500], [-99999, -99999], [0, 0], [-1, 40]]) {
      for (const zoom of [0.2, 1, 3.3, 99]) {
        expect(covers(clampPlacement(frame, photo, tpl, { zoom, px, py }), photo)).toBe(true)
      }
    }
  })

  it('limits zoom to 1..MAX_ZOOM', () => {
    expect(clampPlacement(frame, landscape, tpl, { zoom: 0.1, px: 0, py: 0 }).zoom).toBe(1)
    expect(clampPlacement(frame, landscape, tpl, { zoom: 50, px: 0, py: 0 }).zoom).toBe(MAX_ZOOM)
  })
})

describe('pan', () => {
  it('moves the photo, up to the frame edge', () => {
    const start = centered(frame, landscape, tpl)

    const moved = pan(frame, landscape, tpl, start, 10, 0)
    expect(moved.px).toBeCloseTo(start.px + 10)

    const pushed = pan(frame, landscape, tpl, start, 5000, 5000)
    expect(pushed.px).toBe(0)
    expect(pushed.py).toBe(0)
  })
})

describe('zoomAt', () => {
  it('keeps the photo point under the cursor fixed', () => {
    const start = centered(frame, landscape, tpl)
    const cx = 450
    const cy = 120
    const cover = coverScale(frame, landscape, tpl)
    const pointBefore = { x: (cx - start.px) / cover, y: (cy - start.py) / cover }

    const zoomed = zoomAt(frame, landscape, tpl, start, 2, cx, cy)

    const after = cover * zoomed.zoom
    expect((cx - zoomed.px) / after).toBeCloseTo(pointBefore.x, 3)
    expect((cy - zoomed.py) / after).toBeCloseTo(pointBefore.y, 3)
    expect(covers(zoomed, landscape)).toBe(true)
  })

  it('zooming back out to 1 recentres within bounds', () => {
    const zoomedIn = zoomAt(frame, portrait, tpl, centered(frame, portrait, tpl), 4, 10, 10)

    const out = zoomAt(frame, portrait, tpl, zoomedIn, 1)

    expect(out.zoom).toBe(1)
    expect(covers(out, portrait)).toBe(true)
  })

  it('zooms about the centre when no point is given', () => {
    const start = centered(frame, landscape, tpl)
    const zoomed = zoomAt(frame, landscape, tpl, start, 2)

    expect(zoomed.zoom).toBe(2)
    expect(covers(zoomed, landscape)).toBe(true)
  })
})
