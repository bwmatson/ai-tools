/**
 * Pure operations on a template's frames and the photos in them. Every photo
 * that lands in a frame is placed with geometry.ts's rules, so it always covers
 * its frame and never leaves it. Shared by photo-studio's reducer and
 * photo-booth's review screen.
 */
import { centered, clampPlacement, pan, zoomAt } from './geometry.ts'
import type { Frame, Placement, Rect } from './types.ts'

export interface Size {
  w: number
  h: number
}

/** A photo as placement needs it: an id and its natural size. */
export interface Sized extends Size {
  id: string
}

/** Finds a photo's size by id; undefined for an unknown id. */
export type PhotoLookup = (id: string) => Size | undefined

export function newFrame(rect: Rect, id: string): Frame {
  return { id, x: rect.x, y: rect.y, w: rect.w, h: rect.h, photoId: null, zoom: 1, px: 0, py: 0 }
}

/** Frames for freshly detected rects; a frame keeps the photo the frame in its position held. */
export function framesFor(
  rects: Rect[],
  previous: Frame[],
  lookup: PhotoLookup,
  tpl: Size,
  makeId: () => string,
): Frame[] {
  return rects.map((rect, i) => {
    const frame = newFrame(rect, makeId())
    const photoId = previous[i]?.photoId
    const photo = photoId ? lookup(photoId) : undefined
    return photo && photoId ? { ...frame, photoId, ...centered(frame, photo, tpl) } : frame
  })
}

/** Puts `photo` in frame `frameId`, centred at zoom 1. */
export function place(frames: Frame[], frameId: string, photo: Sized, tpl: Size): Frame[] {
  return frames.map((f) => (f.id === frameId ? { ...f, photoId: photo.id, ...centered(f, photo, tpl) } : f))
}

/**
 * Places photos: the target frame (if any) takes the first, the rest fill
 * empty frames in order. Photos left over stay unplaced.
 */
export function fill(
  frames: Frame[],
  photos: Sized[],
  tpl: Size,
  targetId?: string,
): { frames: Frame[]; filled: number } {
  const queue = [...photos]
  let filled = 0
  const put = (f: Frame, photo: Sized): Frame => {
    filled += 1
    return { ...f, photoId: photo.id, ...centered(f, photo, tpl) }
  }
  const targeted = frames.map((f) => (f.id === targetId && queue.length ? put(f, queue.shift()!) : f))
  const result = targeted.map((f) => (f.id !== targetId && !f.photoId && queue.length ? put(f, queue.shift()!) : f))
  return { frames: result, filled }
}

/**
 * Swaps the photos of two frames; each is recentred in its new frame, since a
 * placement only makes sense for the frame it was made in. Swapping with an
 * empty frame moves the photo.
 */
export function swap(frames: Frame[], aId: string, bId: string, lookup: PhotoLookup, tpl: Size): Frame[] {
  const a = frames.find((f) => f.id === aId)
  const b = frames.find((f) => f.id === bId)
  if (!a || !b || aId === bId) return frames
  const into = (f: Frame, photoId: string | null): Frame => {
    const photo = photoId ? lookup(photoId) : undefined
    return photo && photoId
      ? { ...f, photoId, ...centered(f, photo, tpl) }
      : { ...f, photoId: null, zoom: 1, px: 0, py: 0 }
  }
  return frames.map((f) => (f.id === aId ? into(f, b.photoId) : f.id === bId ? into(f, a.photoId) : f))
}

/** Empties a frame. */
export function clear(frames: Frame[], frameId: string): Frame[] {
  return frames.map((f) => (f.id === frameId ? { ...f, photoId: null } : f))
}

/** Applies `fn` to the placement of a frame that holds a known photo. */
export function updatePlacement(
  frames: Frame[],
  frameId: string,
  lookup: PhotoLookup,
  fn: (frame: Frame, photo: Size) => Placement,
): Frame[] {
  return frames.map((f) => {
    const photo = f.id === frameId && f.photoId ? lookup(f.photoId) : undefined
    return photo ? { ...f, ...fn(f, photo) } : f
  })
}

export const panBy = (frames: Frame[], frameId: string, lookup: PhotoLookup, tpl: Size, dx: number, dy: number) =>
  updatePlacement(frames, frameId, lookup, (f, p) => pan(f, p, tpl, f, dx, dy))

export const panTo = (frames: Frame[], frameId: string, lookup: PhotoLookup, tpl: Size, px: number, py: number) =>
  updatePlacement(frames, frameId, lookup, (f, p) => clampPlacement(f, p, tpl, { ...f, px, py }))

export const zoomTo = (
  frames: Frame[],
  frameId: string,
  lookup: PhotoLookup,
  tpl: Size,
  zoom: number,
  cx?: number,
  cy?: number,
) => updatePlacement(frames, frameId, lookup, (f, p) => zoomAt(f, p, tpl, f, zoom, cx, cy))

export const fit = (frames: Frame[], frameId: string, lookup: PhotoLookup, tpl: Size) =>
  updatePlacement(frames, frameId, lookup, (f, p) => centered(f, p, tpl))

/** A lookup over a list of photos. */
export function lookupIn(photos: readonly Sized[]): PhotoLookup {
  return (id) => photos.find((p) => p.id === id)
}
