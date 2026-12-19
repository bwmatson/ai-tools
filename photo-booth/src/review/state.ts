/**
 * The Review screen's state: which photo is in which frame and how it sits
 * there, with photo-core's rules (a photo always covers its frame, zoom 1..8,
 * a swap recentres both). Pure; the screen sends it gestures.
 */
import { centered, fit, lookupIn, newFrame, panBy, swap, zoomAt, type Frame, type Rect } from 'photo-core'

export interface Size {
  w: number
  h: number
}

export interface TakenPhoto extends Size {
  uri: string
}

export interface ReviewState {
  /** The template's size in pixels: the unit of every offset. */
  tpl: Size
  frames: Frame[]
  /** Size of every photo by uri, kept for those no longer in a frame (a replaced retake). */
  sizes: Record<string, Size>
  selectedId: string | null
}

export type ReviewAction =
  | { type: 'select'; id: string | null }
  | { type: 'pan'; id: string; dx: number; dy: number }
  | { type: 'zoom'; id: string; zoom: number; cx: number; cy: number }
  | { type: 'fit'; id: string }
  | { type: 'swap'; a: string; b: string }
  /** A retake: the photo for frame `index` replaces the old one, centred. */
  | { type: 'retaken'; index: number; photo: TakenPhoto; advance?: boolean }

export const frameId = (index: number) => `f${index}`

export function initReview(rects: Rect[], photos: (TakenPhoto | null)[], tpl: Size): ReviewState {
  const sizes: Record<string, Size> = {}
  const frames = rects.map((r, i) => {
    const frame = newFrame(r, frameId(i))
    const photo = photos[i]
    if (!photo) return frame
    sizes[photo.uri] = { w: photo.w, h: photo.h }
    return { ...frame, photoId: photo.uri, ...centered(frame, photo, tpl) }
  })
  return { tpl, frames, sizes, selectedId: frames.find((f) => f.photoId)?.id ?? frames[0]?.id ?? null }
}

const lookup = (s: ReviewState) => (uri: string) => s.sizes[uri]

export function reduceReview(s: ReviewState, a: ReviewAction): ReviewState {
  switch (a.type) {
    case 'select':
      return { ...s, selectedId: a.id }
    case 'pan':
      return { ...s, frames: panBy(s.frames, a.id, lookup(s), s.tpl, a.dx, a.dy) }
    case 'zoom':
      return {
        ...s,
        frames: s.frames.map((f) => {
          const photo = f.id === a.id && f.photoId ? s.sizes[f.photoId] : undefined
          return photo ? { ...f, ...zoomAt(f, photo, s.tpl, f, a.zoom, a.cx, a.cy) } : f
        }),
      }
    case 'fit':
      return { ...s, frames: fit(s.frames, a.id, lookup(s), s.tpl) }
    case 'swap':
      // The selection follows the photo the guest was holding.
      return { ...s, frames: swap(s.frames, a.a, a.b, lookup(s), s.tpl), selectedId: a.b }
    case 'retaken': {
      const sizes = { ...s.sizes, [a.photo.uri]: { w: a.photo.w, h: a.photo.h } }
      const id = frameId(a.index)
      const frames = s.frames.map((f) => (f.id === id ? { ...f, photoId: a.photo.uri, ...centered(f, a.photo, s.tpl) } : f))
      // `advance`: a frame was just filled, so move on to the next one still empty.
      const next = a.advance ? nextEmpty(frames, a.index) : null
      return { ...s, sizes, frames, selectedId: next ?? id }
    }
  }
}

/** The id of the first empty frame after `index`, wrapping round, or null when none is empty. */
function nextEmpty(frames: Frame[], index: number): string | null {
  for (let step = 1; step < frames.length; step++) {
    const f = frames[(index + step) % frames.length]
    if (!f.photoId) return f.id
  }
  return null
}

/**
 * The session photos that still have to go into their frames: those that are
 * new or were retaken since `placed` (what each frame was last given), and
 * whose size is known. A photo already placed is left alone, so a swap or a
 * pan the guest made is never undone by a later render.
 */
export function photosToPlace(
  photos: (string | null)[],
  sizes: Record<string, Size>,
  placed: (string | null)[],
): { index: number; photo: TakenPhoto }[] {
  const out: { index: number; photo: TakenPhoto }[] = []
  photos.forEach((uri, index) => {
    const size = uri ? sizes[uri] : undefined
    if (uri && size && placed[index] !== uri) out.push({ index, photo: { uri, ...size } })
  })
  return out
}

/** The frame under a point, in template pixels, or null. */
export function frameAt(s: ReviewState, x: number, y: number): Frame | null {
  return (
    s.frames.find((f) => x >= f.x * s.tpl.w && x < (f.x + f.w) * s.tpl.w && y >= f.y * s.tpl.h && y < (f.y + f.h) * s.tpl.h) ??
    null
  )
}

export { lookupIn }
