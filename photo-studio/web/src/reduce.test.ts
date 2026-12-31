// What each action changes, and what it leaves alone.
import { describe, expect, it, vi } from 'vitest'
import type { Frame, Photo } from 'photo-core'
import { detectMessage, initialStudio, reduce, type Action, type Studio } from './studio.ts'

vi.mock('./images.ts', () => {
  let n = 0
  return { uid: (p: string) => `${p}${++n}` }
})

const frame = (id: string, photoId: string | null = null): Frame => ({ id, x: 0, y: 0, w: 0.5, h: 0.5, photoId, zoom: 1, px: 0, py: 0 })
const photo = (id: string): Photo => ({ id, src: id, w: 800, h: 600, name: id })
const template = { src: 't', w: 1000, h: 800, name: 't' }
const rect = { x: 0.1, y: 0.1, w: 0.3, h: 0.3 }

const filled: Studio = {
  ...initialStudio,
  template,
  frames: [frame('a', 'p'), frame('b')],
  photos: [photo('p'), photo('q')],
  selFrame: 'a',
  selPhoto: 'q',
  message: 'm',
}
const toggled: Studio = { ...initialStudio, template, frames: [frame('a', 'p')], photos: [photo('p')], drawing: true, templateOnTop: false, message: 'm' }

const run = (action: Action, state: Studio = filled) => reduce(state, action)
const held = (s: Studio) => s.frames.map((f) => f.photoId)
/** A frame's photo and how it sits, rounded. */
const sits = (s: Studio, i = 0) => {
  const f = s.frames[i]!
  return [f.photoId, f.zoom, Math.round(f.px * 10) / 10, Math.round(f.py * 10) / 10]
}

describe('templates', () => {
  it('takes a new template: its frames keep the photos by position, and drawing stops', () => {
    const next = run({ type: 'template', template: { ...template, name: 'n' }, rects: [rect, rect], templateOnTop: false, message: 'new' }, { ...filled, drawing: true })

    expect(next.template?.name).toBe('n')
    expect(held(next)).toEqual(['p', null])
    expect(next.frames.map((f) => [f.x, f.w])).toEqual([[0.1, 0.3], [0.1, 0.3]])
    expect(next.frames[0]!.id).not.toBe('a')
    expect(next).toMatchObject({ templateOnTop: false, selFrame: null, selPhoto: 'q', drawing: false, message: 'new' })
  })

  it('redetects without changing the template or the drawing mode', () => {
    const next = run({ type: 'redetect', rects: [rect], templateOnTop: true, message: 'again' }, toggled)

    expect(next.template).toBe(template)
    expect(held(next)).toEqual(['p'])
    expect(next).toMatchObject({ templateOnTop: true, selFrame: null, drawing: true, message: 'again' })
  })

  it('works from nothing on the placeholder size', () => {
    const next = reduce(initialStudio, { type: 'addFrame', rect })

    expect(next.frames).toHaveLength(1)
    expect(next.template).toBeNull()
  })
})

describe('photos', () => {
  it('adds photos to the tray and fills the empty frame, keeping the selection', () => {
    const next = run({ type: 'addPhotos', photos: [photo('r')] })

    expect(next.photos.map((p) => p.id)).toEqual(['p', 'q', 'r'])
    expect(held(next)).toEqual(['p', 'r'])
    expect(next).toMatchObject({ selFrame: 'a', message: 'Added 1 photo and filled 1 frame.' })
  })

  it('puts the first of several in the targeted frame and selects it', () => {
    const next = run({ type: 'addPhotos', photos: [photo('r'), photo('s'), photo('t')], frameId: 'b' })

    expect(held(next)).toEqual(['p', 'r'])
    expect(next.photos).toHaveLength(5)
    expect(next).toMatchObject({ selFrame: 'b', message: 'Added 3 photos and filled 1 frame.' })
  })

  it('says so when none were added', () => {
    expect(run({ type: 'addPhotos', photos: [] }).message).toBe('Added 0 photos.')
  })

  it('places a photo by id, and the picked one, selecting the frame and dropping the pick', () => {
    for (const action of [{ type: 'assignById', frameId: 'b', photoId: 'q' }, { type: 'assignPicked', frameId: 'b' }] as const) {
      const next = run(action)

      expect(held(next)).toEqual(['p', 'q'])
      expect(sits(next, 1)).toEqual(['q', 1, -16.7, 0])
      expect(next).toMatchObject({ selFrame: 'b', selPhoto: null })
    }
  })

  it('ignores an unknown photo, and a placing with nothing picked', () => {
    expect(run({ type: 'assignById', frameId: 'b', photoId: 'none' })).toBe(filled)
    expect(reduce(toggled, { type: 'assignPicked', frameId: 'a' })).toBe(toggled)
  })

  it('takes a photo out of a frame but leaves it in the tray', () => {
    const next = run({ type: 'removePhoto', frameId: 'a' })

    expect(held(next)).toEqual([null, null])
    expect(next.photos).toHaveLength(2)
  })

  it('pans, zooms and fits within the frame', () => {
    expect(sits(run({ type: 'pan', frameId: 'a', dx: -10, dy: -20 }))).toEqual(['p', 1, -10, 0])
    expect(sits(run({ type: 'setPan', frameId: 'a', px: -5, py: -6 }))).toEqual(['p', 1, -5, 0])
    expect(sits(run({ type: 'zoom', frameId: 'a', zoom: 2 }))).toEqual(['p', 2, -250, -200])
    expect(sits(run({ type: 'zoom', frameId: 'a', zoom: 2, cx: 10, cy: 20 }))).toEqual(['p', 2, -10, -20])
    expect(sits(run({ type: 'fit', frameId: 'a' }))).toEqual(['p', 1, -16.7, 0])
  })
})

describe('frames and selection', () => {
  it('adds a frame, selects it and says how many there are', () => {
    const next = run({ type: 'addFrame', rect })

    expect(next.frames).toHaveLength(3)
    expect(next.frames[2]).toMatchObject({ ...rect, photoId: null, zoom: 1 })
    expect(next.selFrame).toBe(next.frames[2]!.id)
    expect(next.message).toBe('Frame 3 added. Draw another, or choose Done drawing.')
  })

  it('deletes a frame, clearing the selection only if it was selected', () => {
    expect(run({ type: 'deleteFrame', id: 'a' })).toMatchObject({ frames: [{ id: 'b' }], selFrame: null })
    expect(run({ type: 'deleteFrame', id: 'b' })).toMatchObject({ frames: [{ id: 'a' }], selFrame: 'a' })
  })

  it('clears the frames', () => {
    expect(run({ type: 'clearFrames' })).toMatchObject({
      frames: [],
      selFrame: null,
      message: 'Frames cleared. Use Auto-detect or Draw frame to add new ones.',
    })
  })

  it('selects a frame or a photo; only picking a photo says something', () => {
    expect(run({ type: 'selectFrame', id: 'b' })).toMatchObject({ selFrame: 'b', message: 'm' })
    expect(run({ type: 'selectFrame', id: null }).selFrame).toBeNull()
    expect(run({ type: 'selectPhoto', id: 'p' })).toMatchObject({ selPhoto: 'p', message: 'Photo selected. Click a frame to place it.' })
    expect(run({ type: 'selectPhoto', id: null })).toMatchObject({ selPhoto: null, message: 'm' })
    expect(run({ type: 'message', message: 'hi' }).message).toBe('hi')
  })

  it('moves the template under and over the photos, saying which', () => {
    const under = run({ type: 'toggleLayer' })
    expect(under).toMatchObject({ templateOnTop: false, message: 'Photos now sit on top of the template, clipped to each frame.' })
    expect(run({ type: 'toggleLayer' }, under)).toMatchObject({
      templateOnTop: true,
      message: 'Template now sits on top: photos show only through its transparent areas.',
    })
  })

  it('starts and stops drawing; stopping keeps the message', () => {
    expect(run({ type: 'toggleDraw' })).toMatchObject({
      drawing: true,
      message: 'Drag a box on the template to add a frame. Choose Done drawing when finished.',
    })
    expect(run({ type: 'toggleDraw' }, toggled)).toMatchObject({ drawing: false, message: 'm' })
  })
})

it('says what detection found', () => {
  expect(detectMessage('alpha', 1)).toBe('Found 1 transparent area and turned them into frames. The template sits on top, so photos show through its windows.')
  expect(detectMessage('alpha', 2)).toContain('Found 2 transparent areas')
  expect(detectMessage('light', 1)).toBe('No transparency found, so 1 plain white area was used as frames, with photos on top. Adjust with Draw frame if needed.')
  expect(detectMessage('light', 2)).toContain('2 plain white areas were used')
  expect(detectMessage('none', 1)).toBe('No frame areas found automatically. Choose Draw frame and drag a box over each photo spot.')
})
