import { describe, expect, it } from 'vitest'
import { initialStudio, reduce, type Studio } from './studio.ts'
import type { Frame, Photo } from 'photo-core'

const frame = (id: string, photoId: string | null = null): Frame => ({
  id, x: 0, y: 0, w: 0.5, h: 0.5, photoId, zoom: 1, px: 0, py: 0,
})
const photo = (id: string): Photo => ({ id, src: id, w: 100, h: 100, name: id })
const studio = (frames: Frame[]): Studio => ({ ...initialStudio, template: { src: '', w: 1000, h: 1000, name: 't' }, frames })
const holders = (s: Studio) => s.frames.map((f) => f.photoId)

describe('addPhotos', () => {
  it('fills the empty frames in order', () => {
    const s = reduce(studio([frame('a'), frame('b'), frame('c')]), { type: 'addPhotos', photos: [photo('1'), photo('2')] })

    expect(holders(s)).toEqual(['1', '2', null])
  })

  it('puts the first photo into the targeted frame, even if an earlier frame is empty', () => {
    const s = reduce(studio([frame('a'), frame('b'), frame('c')]), {
      type: 'addPhotos',
      photos: [photo('1'), photo('2')],
      frameId: 'c',
    })

    expect(holders(s)).toEqual(['2', null, '1'])
    expect(s.selFrame).toBe('c')
  })

  it('replaces the photo in a filled target frame', () => {
    const s = reduce(studio([frame('a', 'old'), frame('b')]), { type: 'addPhotos', photos: [photo('1')], frameId: 'a' })

    expect(holders(s)).toEqual(['1', null])
  })
})
