import {
  clear,
  fill,
  fit,
  framesFor,
  lookupIn,
  newFrame,
  panBy,
  panTo,
  place,
  zoomTo,
  type DetectMode,
  type Frame,
  type Photo,
  type Rect,
  type Template,
} from 'photo-core'
import { uid } from './images.ts'

export interface Studio {
  template: Template | null
  frames: Frame[]
  photos: Photo[]
  selFrame: string | null
  /** A photo picked in the tray, waiting to be placed with a tap on a frame (touch screens). */
  selPhoto: string | null
  /** The template is drawn over the photos (they show through its windows), or under them. */
  templateOnTop: boolean
  drawing: boolean
  message: string
}

export const initialStudio: Studio = {
  template: null,
  frames: [],
  photos: [],
  selFrame: null,
  selPhoto: null,
  templateOnTop: true,
  drawing: false,
  message: 'Loading the sample template…',
}

export type Action =
  | { type: 'template'; template: Template; rects: Rect[]; templateOnTop: boolean; message: string }
  | { type: 'redetect'; rects: Rect[]; templateOnTop: boolean; message: string }
  | { type: 'message'; message: string }
  /** New photos fill empty frames in order; with `frameId`, the first goes into that frame. */
  | { type: 'addPhotos'; photos: Photo[]; frameId?: string }
  | { type: 'addFrame'; rect: Rect }
  | { type: 'deleteFrame'; id: string }
  | { type: 'clearFrames' }
  | { type: 'selectFrame'; id: string | null }
  | { type: 'selectPhoto'; id: string | null }
  | { type: 'assignById'; frameId: string; photoId: string }
  | { type: 'assignPicked'; frameId: string }
  | { type: 'removePhoto'; frameId: string }
  | { type: 'pan'; frameId: string; dx: number; dy: number }
  | { type: 'setPan'; frameId: string; px: number; py: number }
  | { type: 'zoom'; frameId: string; zoom: number; cx?: number; cy?: number }
  | { type: 'fit'; frameId: string }
  | { type: 'toggleLayer' }
  | { type: 'toggleDraw' }

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

const frameId = () => uid('f')

/** The size frames are laid over: the template's, or a placeholder's before one is loaded. */
export function dims(s: Studio) {
  return s.template ?? { w: 1200, h: 800 }
}

function assign(s: Studio, frameId: string, photoId: string): Studio {
  const photo = s.photos.find((p) => p.id === photoId)
  if (!photo) return s
  return { ...s, frames: place(s.frames, frameId, photo, dims(s)), selFrame: frameId, selPhoto: null }
}

type Of<T extends Action['type']> = Extract<Action, { type: T }>

function setTemplate(s: Studio, a: Of<'template'>): Studio {
  const next = { ...s, template: a.template }
  return {
    ...next,
    frames: framesFor(a.rects, s.frames, lookupIn(s.photos), a.template, frameId),
    templateOnTop: a.templateOnTop,
    selFrame: null,
    drawing: false,
    message: a.message,
  }
}

function redetect(s: Studio, a: Of<'redetect'>): Studio {
  return {
    ...s,
    frames: framesFor(a.rects, s.frames, lookupIn(s.photos), dims(s), frameId),
    templateOnTop: a.templateOnTop,
    selFrame: null,
    message: a.message,
  }
}

function addPhotos(s: Studio, a: Of<'addPhotos'>): Studio {
  // The target frame (if any) takes the first photo; the rest go to empty frames in order.
  const { frames, filled } = fill(s.frames, a.photos, dims(s), a.frameId)
  return {
    ...s,
    photos: [...s.photos, ...a.photos],
    frames,
    selFrame: a.frameId ?? s.selFrame,
    message:
      `Added ${plural(a.photos.length, 'photo')}` +
      (filled ? ` and filled ${plural(filled, 'frame')}.` : '.'),
  }
}

function addFrame(s: Studio, a: Of<'addFrame'>): Studio {
  const frame = newFrame(a.rect, frameId())
  return {
    ...s,
    frames: [...s.frames, frame],
    selFrame: frame.id,
    message: `Frame ${s.frames.length + 1} added. Draw another, or choose Done drawing.`,
  }
}

function toggleLayer(s: Studio): Studio {
  const templateOnTop = !s.templateOnTop
  return {
    ...s,
    templateOnTop,
    message: templateOnTop
      ? 'Template now sits on top: photos show only through its transparent areas.'
      : 'Photos now sit on top of the template, clipped to each frame.',
  }
}

const reducers: { [T in Action['type']]: (s: Studio, a: Of<T>) => Studio } = {
  template: setTemplate,
  redetect,
  message: (s, a) => ({ ...s, message: a.message }),
  addPhotos,
  addFrame,
  deleteFrame: (s, a) => ({
    ...s,
    frames: s.frames.filter((f) => f.id !== a.id),
    selFrame: s.selFrame === a.id ? null : s.selFrame,
  }),
  clearFrames: (s) => ({
    ...s,
    frames: [],
    selFrame: null,
    message: 'Frames cleared. Use Auto-detect or Draw frame to add new ones.',
  }),
  selectFrame: (s, a) => ({ ...s, selFrame: a.id }),
  selectPhoto: (s, a) => ({
    ...s,
    selPhoto: a.id,
    message: a.id ? 'Photo selected. Click a frame to place it.' : s.message,
  }),
  assignById: (s, a) => assign(s, a.frameId, a.photoId),
  assignPicked: (s, a) => (s.selPhoto ? assign(s, a.frameId, s.selPhoto) : s),
  removePhoto: (s, a) => ({ ...s, frames: clear(s.frames, a.frameId) }),
  pan: (s, a) => ({ ...s, frames: panBy(s.frames, a.frameId, lookupIn(s.photos), dims(s), a.dx, a.dy) }),
  setPan: (s, a) => ({ ...s, frames: panTo(s.frames, a.frameId, lookupIn(s.photos), dims(s), a.px, a.py) }),
  zoom: (s, a) => ({ ...s, frames: zoomTo(s.frames, a.frameId, lookupIn(s.photos), dims(s), a.zoom, a.cx, a.cy) }),
  fit: (s, a) => ({ ...s, frames: fit(s.frames, a.frameId, lookupIn(s.photos), dims(s)) }),
  toggleLayer,
  toggleDraw: (s) => ({
    ...s,
    drawing: !s.drawing,
    message: s.drawing ? s.message : 'Drag a box on the template to add a frame. Choose Done drawing when finished.',
  }),
}

export function reduce(s: Studio, a: Action): Studio {
  const reducer = reducers[a.type] as (s: Studio, a: Action) => Studio
  return reducer(s, a)
}

export function detectMessage(mode: DetectMode, n: number): string {
  if (mode === 'alpha')
    return `Found ${plural(n, 'transparent area')} and turned them into frames. The template sits on top, so photos show through its windows.`
  if (mode === 'light')
    return `No transparency found, so ${plural(n, 'plain white area')} ${n === 1 ? 'was' : 'were'} used as frames, with photos on top. Adjust with Draw frame if needed.`
  return 'No frame areas found automatically. Choose Draw frame and drag a box over each photo spot.'
}
