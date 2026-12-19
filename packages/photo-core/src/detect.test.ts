import { describe, expect, it } from 'vitest'
import { detectFrames, detectSize, downscale, readingOrder, type Pixels } from './detect.ts'

// Ported from photo-studio/backend/tests/test_detect.py, which this module replaces.

type RGBA = [number, number, number, number]

function image(width: number, height: number, fill: RGBA): Pixels {
  const data = new Uint8ClampedArray(width * height * 4)
  for (let i = 0; i < width * height; i++) data.set(fill, i * 4)
  return { width, height, data }
}

/** Fills the box (x, y, w, h), in pixels. */
function rect(img: Pixels, x: number, y: number, w: number, h: number, fill: RGBA) {
  for (let yy = y; yy < y + h; yy++) for (let xx = x; xx < x + w; xx++) img.data.set(fill, (yy * img.width + xx) * 4)
}

const CREAM: RGBA = [241, 236, 226, 255]
const CLEAR: RGBA = [0, 0, 0, 0]

/** A 1200x800 opaque cream template with transparent windows at `holes` (x, y, w, h). */
function template(holes: [number, number, number, number][], width = 1200, height = 800): Pixels {
  const img = image(width, height, CREAM)
  for (const [x, y, w, h] of holes) rect(img, x, y, w, h, CLEAR)
  return img
}

const HOLES: [number, number, number, number][] = [
  [64, 64, 640, 612],
  [744, 64, 392, 290],
  [744, 386, 392, 290],
]

describe('detectFrames', () => {
  it('turns transparent windows into frames, in reading order', () => {
    const result = detectFrames(template(HOLES))

    expect(result.mode).toBe('alpha')
    expect(result.frames).toHaveLength(3)
    const [left, topRight, bottomRight] = result.frames
    expect(left.x).toBeLessThan(topRight.x)
    expect(topRight.x).toBeCloseTo(bottomRight.x, 5)
    expect(topRight.y).toBeLessThan(bottomRight.y)
  })

  it('matches a window within a pixel of the downscaled grid (the 1 px grow included)', () => {
    const [frame] = detectFrames(template([[120, 80, 600, 400]])).frames

    expect(Math.abs(frame.x - 120 / 1200)).toBeLessThan(0.01)
    expect(Math.abs(frame.y - 80 / 800)).toBeLessThan(0.01)
    expect(Math.abs(frame.w - 600 / 1200)).toBeLessThan(0.01)
    expect(Math.abs(frame.h - 400 / 800)).toBeLessThan(0.01)
  })

  it('ignores specks', () => {
    const result = detectFrames(template([[10, 10, 6, 6], [300, 200, 400, 300]]))

    expect(result.frames).toHaveLength(1)
  })

  it('falls back to white areas, but not the white page around the design', () => {
    const img = image(1000, 600, [255, 255, 255, 255])
    rect(img, 100, 100, 800, 400, [40, 40, 40, 255]) // the design
    rect(img, 200, 200, 200, 200, [255, 255, 255, 255]) // a white window in it

    const result = detectFrames(img)

    expect(result.mode).toBe('light')
    expect(result.frames).toHaveLength(1)
    expect(Math.abs(result.frames[0].x - 0.2)).toBeLessThan(0.01)
  })

  it('finds nothing in a template with nothing to find', () => {
    const result = detectFrames(image(400, 300, [30, 60, 90, 255]))

    expect(result).toEqual({ mode: 'none', frames: [] })
  })

  it('works on an image already at the detection size', () => {
    const small = template([[40, 40, 200, 120]], 480, 320)

    const [frame] = detectFrames(small).frames

    expect(frame.x).toBeCloseTo(39 / 480, 5) // grown by 1 px
    expect(frame.w).toBeCloseTo(202 / 480, 5)
  })

  it('keeps an L-shaped window as one frame', () => {
    const img = template([])
    rect(img, 100, 100, 400, 100, CLEAR)
    rect(img, 100, 100, 100, 400, CLEAR)

    expect(detectFrames(img).frames).toHaveLength(1)
  })
})

describe('detectSize', () => {
  it('shrinks the long side to the limit and keeps the aspect ratio', () => {
    expect(detectSize(1200, 800)).toEqual({ width: 480, height: 320 })
    expect(detectSize(800, 2400)).toEqual({ width: 160, height: 480 })
  })

  it('leaves small images alone', () => {
    expect(detectSize(300, 200)).toEqual({ width: 300, height: 200 })
  })
})

describe('downscale', () => {
  it('averages the area each output pixel covers', () => {
    const img = image(4, 2, [0, 0, 0, 255])
    rect(img, 0, 0, 2, 2, [200, 100, 50, 0])

    const out = downscale(img, 2, 1)

    expect([...out.data]).toEqual([200, 100, 50, 0, 0, 0, 0, 255])
  })

  it('handles ratios that are not whole numbers', () => {
    const out = downscale(image(5, 3, [10, 20, 30, 40]), 2, 2)

    expect([...out.data.slice(0, 4)]).toEqual([10, 20, 30, 40])
  })
})

describe('readingOrder', () => {
  it('groups frames with close tops into a row, left to right', () => {
    const r = (x: number, y: number) => ({ x, y, w: 0.1, h: 0.1 })

    expect(readingOrder([r(0.5, 0.52), r(0.1, 0.5), r(0.1, 0.1)])).toEqual([r(0.1, 0.1), r(0.1, 0.5), r(0.5, 0.52)])
  })
})
