// Characterization: every action's effect on the whole state.
import { expect, it, vi } from 'vitest'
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

const states: Record<string, Studio> = {
  initial: initialStudio,
  filled: {
    ...initialStudio,
    template,
    frames: [frame('a', 'p'), frame('b')],
    photos: [photo('p'), photo('q')],
    selFrame: 'a',
    selPhoto: 'q',
    message: 'm',
  },
  toggled: { ...initialStudio, template, frames: [frame('a', 'p')], photos: [photo('p')], drawing: true, templateOnTop: false, message: 'm' },
}

const actions: Action[] = [
  { type: 'template', template, rects: [rect, rect], templateOnTop: false, message: 'new' },
  { type: 'redetect', rects: [rect], templateOnTop: false, message: 'again' },
  { type: 'message', message: 'hi' },
  { type: 'addPhotos', photos: [photo('r')] },
  { type: 'addPhotos', photos: [photo('r'), photo('s'), photo('t')], frameId: 'b' },
  { type: 'addPhotos', photos: [] },
  { type: 'addFrame', rect },
  { type: 'deleteFrame', id: 'a' },
  { type: 'deleteFrame', id: 'b' },
  { type: 'clearFrames' },
  { type: 'selectFrame', id: 'b' },
  { type: 'selectFrame', id: null },
  { type: 'selectPhoto', id: 'p' },
  { type: 'selectPhoto', id: null },
  { type: 'assignById', frameId: 'b', photoId: 'q' },
  { type: 'assignById', frameId: 'b', photoId: 'none' },
  { type: 'assignPicked', frameId: 'b' },
  { type: 'removePhoto', frameId: 'a' },
  { type: 'pan', frameId: 'a', dx: -10, dy: -20 },
  { type: 'setPan', frameId: 'a', px: -5, py: -6 },
  { type: 'zoom', frameId: 'a', zoom: 2 },
  { type: 'zoom', frameId: 'a', zoom: 2, cx: 10, cy: 20 },
  { type: 'fit', frameId: 'a' },
  { type: 'toggleLayer' },
  { type: 'toggleDraw' },
]

it.each(Object.keys(states))('reduces every action from the %s state', (name) => {
  const before = states[name]!
  const results = actions.map((action) => {
    const after = reduce(before, action)
    return { action: action.type, same: after === before, after }
  })
  expect(results).toMatchSnapshot()
})

it('says what detection found', () => {
  expect((['alpha', 'light', 'none'] as const).flatMap((mode) => [1, 2].map((n) => detectMessage(mode, n)))).toMatchSnapshot()
})
