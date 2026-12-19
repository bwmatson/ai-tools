import { coverScale } from 'photo-core'
import { describe, expect, it } from 'vitest'
import { frameAt, frameId, initReview, photosToPlace, reduceReview, type ReviewState, type TakenPhoto } from './state.ts'

const tpl = { w: 600, h: 900 }
const rects = [
  { x: 0.1, y: 0.05, w: 0.8, h: 0.3 },
  { x: 0.1, y: 0.4, w: 0.8, h: 0.3 },
]
const wide: TakenPhoto = { uri: 'a.jpg', w: 4000, h: 3000 }
const tall: TakenPhoto = { uri: 'b.jpg', w: 3000, h: 4000 }

const start = (): ReviewState => initReview(rects, [wide, tall], tpl)

describe('initReview', () => {
  it('puts each photo in its frame, centred, and selects the first', () => {
    const s = start()
    expect(s.frames.map((f) => f.photoId)).toEqual(['a.jpg', 'b.jpg'])
    expect(s.frames[0]).toMatchObject({ zoom: 1 })
    expect(s.selectedId).toBe('f0')
  })
})

describe('gestures', () => {
  it('pans, and a photo never leaves its frame', () => {
    let s = start()
    const before = s.frames[1]!
    s = reduceReview(s, { type: 'pan', id: 'f1', dx: 100000, dy: 100000 })
    expect(s.frames[1]!.px).toBe(0)
    expect(s.frames[1]!.py).toBe(0)
    s = reduceReview(s, { type: 'pan', id: 'f1', dx: -100000, dy: -100000 })
    const scale = coverScale(rects[1]!, tall, tpl)
    expect(s.frames[1]!.px).toBeCloseTo(rects[1]!.w * tpl.w - tall.w * scale)
    expect(before.zoom).toBe(1)
  })

  it('zooms within 1..8 around a point', () => {
    let s = start()
    s = reduceReview(s, { type: 'zoom', id: 'f0', zoom: 3, cx: 100, cy: 50 })
    expect(s.frames[0]!.zoom).toBe(3)
    s = reduceReview(s, { type: 'zoom', id: 'f0', zoom: 100, cx: 100, cy: 50 })
    expect(s.frames[0]!.zoom).toBe(8)
    s = reduceReview(s, { type: 'fit', id: 'f0' })
    expect(s.frames[0]!.zoom).toBe(1)
  })
})

describe('swap', () => {
  it('trades the photos, recentres both and selects the one the guest held', () => {
    let s = start()
    s = reduceReview(s, { type: 'zoom', id: 'f0', zoom: 4, cx: 0, cy: 0 })
    s = reduceReview(s, { type: 'swap', a: 'f0', b: 'f1' })
    expect(s.frames.map((f) => f.photoId)).toEqual(['b.jpg', 'a.jpg'])
    expect(s.frames.map((f) => f.zoom)).toEqual([1, 1])
    expect(s.selectedId).toBe('f1')
  })
})

describe('retake', () => {
  it('replaces only that frame’s photo, centred, and keeps the others as they were', () => {
    let s = start()
    s = reduceReview(s, { type: 'zoom', id: 'f0', zoom: 2, cx: 10, cy: 10 })
    const f0 = s.frames[0]!
    s = reduceReview(s, { type: 'retaken', index: 1, photo: { uri: 'b2.jpg', w: 4000, h: 3000 } })
    expect(s.frames[0]).toEqual(f0)
    expect(s.frames[1]).toMatchObject({ photoId: 'b2.jpg', zoom: 1 })
    expect(s.selectedId).toBe(frameId(1))
  })
})

describe('retake that fills an empty frame', () => {
  const empty = () => initReview([{ x: 0, y: 0, w: 1, h: 0.3 }, { x: 0, y: 0.35, w: 1, h: 0.3 }, { x: 0, y: 0.7, w: 1, h: 0.3 }], [], { w: 600, h: 900 })
  const photo = (uri: string) => ({ uri, w: 4000, h: 3000 })

  it('selects the first frame when nothing is filled yet', () => {
    expect(empty().selectedId).toBe('f0')
  })

  it('with advance, moves on to the next empty frame, wrapping round, and stays put when none is left', () => {
    let s = reduceReview(empty(), { type: 'retaken', index: 1, photo: photo('b'), advance: true })
    expect(s.selectedId).toBe('f2')
    s = reduceReview(s, { type: 'retaken', index: 2, photo: photo('c'), advance: true })
    expect(s.selectedId).toBe('f0')
    s = reduceReview(s, { type: 'retaken', index: 0, photo: photo('a'), advance: true })
    expect(s.selectedId).toBe('f0')
  })

  it('without advance, selects the frame that was filled', () => {
    const s = reduceReview(empty(), { type: 'retaken', index: 1, photo: photo('b') })
    expect(s.selectedId).toBe('f1')
  })

  it('a swap into an empty frame moves the photo', () => {
    let s = reduceReview(empty(), { type: 'retaken', index: 0, photo: photo('a') })
    s = reduceReview(s, { type: 'swap', a: 'f0', b: 'f1' })
    expect(s.frames.map((f) => f.photoId)).toEqual([null, 'a', null])
  })
})

describe('frameAt', () => {
  it('finds the frame under a template point', () => {
    const s = start()
    expect(frameAt(s, 300, 100)?.id).toBe('f0')
    expect(frameAt(s, 300, 450)?.id).toBe('f1')
    expect(frameAt(s, 5, 5)).toBeNull()
  })
})

describe('photosToPlace', () => {
  const sizes = { 'a.jpg': { w: 100, h: 80 }, 'b.jpg': { w: 100, h: 80 } }

  it('places new photos whose size is known', () => {
    expect(photosToPlace(['a.jpg', 'b.jpg', null], sizes, [])).toEqual([
      { index: 0, photo: { uri: 'a.jpg', w: 100, h: 80 } },
      { index: 1, photo: { uri: 'b.jpg', w: 100, h: 80 } },
    ])
  })

  it('waits for a photo whose size is not known yet', () => {
    expect(photosToPlace(['c.jpg'], sizes, [])).toEqual([])
  })

  it('leaves a photo alone once placed, so a swap is not undone', () => {
    expect(photosToPlace(['a.jpg', 'b.jpg'], sizes, ['a.jpg', 'b.jpg'])).toEqual([])
  })

  it('places a retaken photo again', () => {
    const more = { ...sizes, 'c.jpg': { w: 100, h: 80 } }
    expect(photosToPlace(['a.jpg', 'c.jpg'], more, ['a.jpg', 'b.jpg'])).toEqual([{ index: 1, photo: { uri: 'c.jpg', w: 100, h: 80 } }])
  })
})
