// Characterization: the exact frames found on generated templates, including ragged ones.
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

describe('detectFrames on generated scenes', () => {
  it.each(Array.from({ length: 24 }, (_, i) => i + 1))('scene %i', (seed) => {
    expect(detectFrames(scene(seed, 160, 120))).toMatchSnapshot()
  })

  it('shrinks a large one first', () => {
    expect(detectFrames(scene(7, 1280, 960))).toMatchSnapshot()
  })

  it('takes another size limit', () => {
    expect(detectFrames(scene(9, 320, 240), 100)).toMatchSnapshot()
  })
})
