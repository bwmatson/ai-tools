import { describe, expect, it } from 'vitest'
import { centered } from './geometry.ts'
import { clear, fill, framesFor, lookupIn, newFrame, panBy, place, swap } from './placement.ts'

const tpl = { w: 1200, h: 800 }
const wide = { id: 'wide', w: 3000, h: 1000 }
const tall = { id: 'tall', w: 1000, h: 3000 }
const lookup = lookupIn([wide, tall])
const frames = () => [
  newFrame({ x: 0.1, y: 0.1, w: 0.4, h: 0.4 }, 'a'),
  newFrame({ x: 0.6, y: 0.1, w: 0.3, h: 0.6 }, 'b'),
  newFrame({ x: 0.1, y: 0.6, w: 0.4, h: 0.3 }, 'c'),
]

describe('fill', () => {
  it('gives the target frame the first photo and fills empty frames with the rest', () => {
    const { frames: out, filled } = fill(frames(), [wide, tall], tpl, 'c')

    expect(out.map((f) => f.photoId)).toEqual(['tall', null, 'wide'])
    expect(filled).toBe(2)
  })

  it('without a target, fills empty frames in order', () => {
    expect(fill(frames(), [wide], tpl).frames.map((f) => f.photoId)).toEqual(['wide', null, null])
  })
})

describe('swap', () => {
  it('exchanges photos and recentres each in its new frame', () => {
    let out = place(place(frames(), 'a', wide, tpl), 'b', tall, tpl)
    out = panBy(out, 'a', lookup, tpl, -100, 0) // moved off-centre

    out = swap(out, 'a', 'b', lookup, tpl)

    const [a, b] = out
    expect(a.photoId).toBe('tall')
    expect(b.photoId).toBe('wide')
    expect({ zoom: a.zoom, px: a.px, py: a.py }).toEqual(centered(a, tall, tpl))
    expect({ zoom: b.zoom, px: b.px, py: b.py }).toEqual(centered(b, wide, tpl))
  })

  it('moves a photo into an empty frame', () => {
    const out = swap(place(frames(), 'a', wide, tpl), 'a', 'c', lookup, tpl)

    expect(out.map((f) => f.photoId)).toEqual([null, null, 'wide'])
  })

  it('leaves frames alone for the same or an unknown frame', () => {
    const start = place(frames(), 'a', wide, tpl)

    expect(swap(start, 'a', 'a', lookup, tpl)).toBe(start)
    expect(swap(start, 'a', 'zzz', lookup, tpl)).toBe(start)
  })
})

describe('framesFor', () => {
  it('keeps the photo each position held when frames are re-detected', () => {
    const previous = place(frames(), 'b', tall, tpl)
    let n = 0

    const out = framesFor([{ x: 0, y: 0, w: 0.5, h: 0.5 }, { x: 0.5, y: 0, w: 0.5, h: 0.5 }], previous, lookup, tpl, () => `n${n++}`)

    expect(out.map((f) => [f.id, f.photoId])).toEqual([
      ['n0', null],
      ['n1', 'tall'],
    ])
  })
})

describe('clear', () => {
  it('empties one frame', () => {
    expect(clear(place(frames(), 'a', wide, tpl), 'a')[0].photoId).toBeNull()
  })
})
