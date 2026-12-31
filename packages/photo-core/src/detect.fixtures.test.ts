// What is found on generated templates, including ragged ones.
import { describe, expect, it } from 'vitest'
import { detectFrames, type Pixels } from './detect.ts'

/** A repeatable pseudo-random sequence. */
function random(seed: number) {
  return () => (seed = (seed * 48271) % 2147483647) / 2147483647
}

/** Random rectangles of clear, white, half-clear and dark over a cream ground, and specks. */
function scene(seed: number, width: number, height: number): Pixels {
  const r = random(seed)
  const data = new Uint8ClampedArray(width * height * 4)
  for (let i = 0; i < width * height; i++) data.set([241, 236, 226, 255], i * 4)
  const fills = seed % 2 ? [[0, 0, 0, 0], [255, 255, 255, 255], [9, 9, 9, 255]] : [[255, 255, 255, 255], [250, 250, 250, 210], [9, 9, 9, 255]]
  for (let n = 0; n < 40; n++) {
    const w = 1 + Math.floor(r() * (n % 3 ? width / 4 : 4))
    const h = 1 + Math.floor(r() * (n % 3 ? height / 4 : 4))
    const x = Math.floor(r() * (width - w + 1))
    const y = Math.floor(r() * (height - h + 1))
    const fill = fills[Math.floor(r() * fills.length)]!
    for (let yy = y; yy < y + h; yy++) for (let xx = x; xx < x + w; xx++) data.set(fill, (yy * width + xx) * 4)
  }
  return { width, height, data }
}

/** The frames as [x, y, w, h] in pixels of the grid detection ran on. */
const boxes = (result: ReturnType<typeof detectFrames>, width: number, height: number) =>
  result.frames.map((f) => [f.x * width, f.y * height, f.w * width, f.h * height].map(Math.round))

describe('detectFrames on generated scenes', () => {
  // [seed, mode, number of frames]
  it.each([
    [1, 'alpha', 5], [2, 'light', 7], [3, 'alpha', 5], [4, 'light', 8], [5, 'alpha', 3], [6, 'light', 8],
    [7, 'alpha', 3], [8, 'light', 6], [9, 'alpha', 4], [10, 'light', 5], [11, 'alpha', 5], [12, 'light', 8],
    [13, 'alpha', 7], [14, 'light', 8], [15, 'alpha', 3], [16, 'light', 5], [17, 'alpha', 6], [18, 'light', 4],
    [19, 'alpha', 5], [20, 'light', 9], [21, 'alpha', 3], [22, 'light', 6], [23, 'alpha', 5], [24, 'light', 7],
  ])('scene %i is %s with %i frames', (seed, mode, count) => {
    const found = detectFrames(scene(seed, 160, 120))

    expect([found.mode, found.frames.length]).toEqual([mode, count])
  })

  it('places the transparent windows', () => {
    expect(boxes(detectFrames(scene(1, 160, 120)), 160, 120)).toEqual([
      [77, 14, 23, 21],
      [45, 40, 23, 28],
      [53, 58, 77, 32],
      [129, 61, 25, 6],
      [103, 104, 41, 7],
    ])
  })

  it('places the white areas', () => {
    expect(boxes(detectFrames(scene(2, 160, 120)), 160, 120)).toEqual([
      [12, 17, 36, 44],
      [110, 24, 38, 14],
      [68, 45, 26, 4],
      [60, 53, 9, 11],
      [12, 67, 53, 30],
      [88, 88, 23, 21],
      [26, 99, 11, 10],
    ])
  })

  it('joins arms that only meet further down into one frame', () => {
    const data = new Uint8ClampedArray(100 * 100 * 4).fill(255)
    const clear = (x: number, y: number, w: number, h: number) => {
      for (let yy = y; yy < y + h; yy++) data.fill(0, (yy * 100 + x) * 4, (yy * 100 + x + w) * 4)
    }
    clear(20, 20, 10, 50)
    clear(60, 20, 10, 50)
    clear(20, 60, 50, 10)

    expect(boxes(detectFrames({ width: 100, height: 100, data }), 100, 100)).toEqual([[19, 19, 52, 52]])
  })

  it('shrinks a large one first', () => {
    expect(boxes(detectFrames(scene(7, 1280, 960)), 480, 360)).toEqual([
      [1, 8, 274, 135],
      [29, 154, 170, 165],
      [241, 198, 146, 114],
    ])
  })

  it('takes another size limit', () => {
    expect(boxes(detectFrames(scene(9, 320, 240), 100), 100, 75)).toEqual([
      [1, 19, 13, 17],
      [48, 19, 23, 12],
      [7, 51, 19, 18],
      [37, 62, 16, 8],
    ])
  })
})
