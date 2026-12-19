import type { Frame, Photo, Placement, Rect } from './types.ts'

export const MAX_ZOOM = 8

interface Size {
  w: number
  h: number
}

/** The frame's size in template pixels. */
export function frameSize(frame: Rect, tpl: Size): Size {
  return { w: frame.w * tpl.w, h: frame.h * tpl.h }
}

/** Scale at which the photo just covers the frame (zoom 1). */
export function coverScale(frame: Rect, photo: Size, tpl: Size): number {
  const f = frameSize(frame, tpl)
  return Math.max(f.w / photo.w, f.h / photo.h)
}

/**
 * Keeps a placement valid: zoom within 1..MAX_ZOOM, and the photo covering the
 * frame completely, so it can never be dragged past the frame's bounds.
 */
export function clampPlacement(frame: Rect, photo: Size, tpl: Size, p: Placement): Placement {
  const f = frameSize(frame, tpl)
  const zoom = Math.min(MAX_ZOOM, Math.max(1, p.zoom || 1))
  const s = coverScale(frame, photo, tpl) * zoom
  return {
    zoom,
    px: Math.min(0, Math.max(f.w - photo.w * s, p.px)),
    py: Math.min(0, Math.max(f.h - photo.h * s, p.py)),
  }
}

/** The photo at zoom 1, centred in the frame. */
export function centered(frame: Rect, photo: Size, tpl: Size): Placement {
  const f = frameSize(frame, tpl)
  const s = coverScale(frame, photo, tpl)
  return { zoom: 1, px: (f.w - photo.w * s) / 2, py: (f.h - photo.h * s) / 2 }
}

/** Moves the photo by (dx, dy) template pixels, staying inside the frame. */
export function pan(frame: Rect, photo: Size, tpl: Size, p: Placement, dx: number, dy: number): Placement {
  return clampPlacement(frame, photo, tpl, { ...p, px: p.px + dx, py: p.py + dy })
}

/**
 * Zooms to `newZoom`, keeping the photo point under (cx, cy) fixed. (cx, cy) is
 * in template pixels from the frame's top-left; omitted, the frame's centre.
 */
export function zoomAt(
  frame: Rect,
  photo: Size,
  tpl: Size,
  p: Placement,
  newZoom: number,
  cx?: number,
  cy?: number,
): Placement {
  const f = frameSize(frame, tpl)
  const ax = cx ?? f.w / 2
  const ay = cy ?? f.h / 2
  const cover = coverScale(frame, photo, tpl)
  const zoom = Math.min(MAX_ZOOM, Math.max(1, newZoom))
  const before = cover * p.zoom
  const after = cover * zoom
  const ix = (ax - p.px) / before
  const iy = (ay - p.py) / before
  return clampPlacement(frame, photo, tpl, { zoom, px: ax - ix * after, py: ay - iy * after })
}

/** The photo's box inside its frame, as percentages of the frame, for CSS. */
export function placementCss(frame: Frame, photo: Photo, tpl: Size) {
  const f = frameSize(frame, tpl)
  const s = coverScale(frame, photo, tpl) * frame.zoom
  return {
    width: ((photo.w * s) / f.w) * 100,
    left: (frame.px / f.w) * 100,
    top: (frame.py / f.h) * 100,
  }
}
