/**
 * Finds the photo frames in a template image.
 *
 * A template's frames are the bounds a photo may not leave. Two things mark
 * them, tried in this order:
 *
 * - `alpha`: transparent windows (alpha < 128), the usual PNG template;
 * - `light`: failing that, plain white areas (opaque, every channel > 240) that
 *   do not touch the template's edge, so the white page around a design is not
 *   mistaken for a frame.
 *
 * Each connected area becomes its bounding box, as fractions of the template.
 * The image is shrunk to DETECT_MAX_SIDE first: frames are coarse shapes, and
 * this keeps detection fast on a phone or a booth's slow board.
 *
 * Pure TypeScript over raw RGBA, so the browser (canvas `getImageData`) and
 * React Native (Skia `readPixels`) run the same code.
 */
import type { DetectResult, Rect } from './types.ts'

/** Smaller areas are specks, not frames (a fraction of the downscaled template). */
export const MIN_AREA = 0.004
/** Frames whose tops are within this fraction of the height share a row. */
export const ROW_TOLERANCE = 0.05
/** Templates are shrunk so their long side is at most this many pixels before detection. */
export const DETECT_MAX_SIDE = 480

/** Raw pixels, 4 bytes (RGBA) per pixel, row by row. */
export interface Pixels {
  width: number
  height: number
  data: Uint8Array | Uint8ClampedArray
}

/** The size a `width`×`height` template is shrunk to for detection. */
export function detectSize(width: number, height: number, maxSide = DETECT_MAX_SIDE): { width: number; height: number } {
  const scale = Math.min(1, maxSide / Math.max(width, height))
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) }
}

/** For each output index along one axis: the source indices it covers and how much of each. */
function spans(from: number, to: number): { start: number; weights: number[] }[] {
  const ratio = from / to
  return Array.from({ length: to }, (_, i) => {
    const lo = i * ratio
    const hi = (i + 1) * ratio
    const start = Math.floor(lo)
    const weights: number[] = []
    for (let j = start; j < Math.min(from, Math.ceil(hi)); j++) {
      weights.push(Math.min(hi, j + 1) - Math.max(lo, j))
    }
    return { start, weights }
  })
}

/** Shrinks pixels to `width`×`height` by averaging the area each output pixel covers. */
export function downscale(src: Pixels, width: number, height: number): Pixels {
  if (width >= src.width && height >= src.height) return src
  const xs = spans(src.width, width)
  const ys = spans(src.height, height)
  const out = new Uint8ClampedArray(width * height * 4)
  const acc = [0, 0, 0, 0]
  for (let oy = 0; oy < height; oy++) {
    const ySpan = ys[oy]
    for (let ox = 0; ox < width; ox++) {
      const xSpan = xs[ox]
      acc[0] = acc[1] = acc[2] = acc[3] = 0
      let total = 0
      for (let j = 0; j < ySpan.weights.length; j++) {
        const row = (ySpan.start + j) * src.width
        const wy = ySpan.weights[j]
        for (let i = 0; i < xSpan.weights.length; i++) {
          const w = wy * xSpan.weights[i]
          const p = (row + xSpan.start + i) * 4
          acc[0] += src.data[p] * w
          acc[1] += src.data[p + 1] * w
          acc[2] += src.data[p + 2] * w
          acc[3] += src.data[p + 3] * w
          total += w
        }
      }
      const o = (oy * width + ox) * 4
      for (let c = 0; c < 4; c++) out[o + c] = Math.round(acc[c] / total)
    }
  }
  return { width, height, data: out }
}

function find(parent: Int32Array, i: number): number {
  while (parent[i] !== i) {
    parent[i] = parent[parent[i]]
    i = parent[i]
  }
  return i
}

/** The label of a masked pixel, from the labels above and left of it (0: none), joining the two when both are set. */
function join(parent: Int32Array, up: number, left: number): number {
  if (!up || !left) return up || left
  const a = find(parent, up)
  const b = find(parent, left)
  parent[Math.max(a, b)] = Math.min(a, b)
  return Math.min(a, b)
}

/** Two-pass labelling with union-find: label 0 is background. */
function label(mask: Uint8Array, width: number, height: number): { labels: Int32Array; parent: Int32Array } {
  const labels = new Int32Array(width * height)
  const parent = new Int32Array(width * height + 1)
  let next = 1
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const i = y * width + x
      if (!mask[i]) continue
      const up = y > 0 ? labels[i - width] : 0
      const left = x > 0 ? labels[i - 1] : 0
      if (!up && !left) {
        parent[next] = next
        labels[i] = next++
      } else {
        labels[i] = join(parent, up, left)
      }
    }
  }
  return { labels, parent }
}

interface Area {
  count: number
  x0: number
  y0: number
  x1: number
  y1: number
}

/** Adds a pixel to its area. Pixels arrive row by row, so the top never moves. */
function extend(a: Area, x: number, y: number) {
  a.count++
  if (x < a.x0) a.x0 = x
  if (x > a.x1) a.x1 = x
  if (y > a.y1) a.y1 = y
}

/** The size and extent of each labelled area. */
function measure(labels: Int32Array, parent: Int32Array, width: number, height: number): Iterable<Area> {
  const areas = new Map<number, Area>()
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const label = labels[y * width + x]
      if (!label) continue
      const root = find(parent, label)
      const a = areas.get(root)
      if (a) extend(a, x, y)
      else areas.set(root, { count: 1, x0: x, y0: y, x1: x, y1: y })
    }
  }
  return areas.values()
}

const touchesEdge = (a: Area, width: number, height: number) =>
  a.x0 === 0 || a.y0 === 0 || a.x1 === width - 1 || a.y1 === height - 1

/** An area's box, grown by `grow` pixels, as fractions of the mask. */
function toRect(a: Area, width: number, height: number, grow: number): Rect {
  const x0 = Math.max(0, a.x0 - grow)
  const y0 = Math.max(0, a.y0 - grow)
  const x1 = Math.min(width - 1, a.x1 + grow)
  const y1 = Math.min(height - 1, a.y1 + grow)
  return { x: x0 / width, y: y0 / height, w: (x1 - x0 + 1) / width, h: (y1 - y0 + 1) / height }
}

/** The bounding boxes of the mask's 4-connected areas, as fractions of the mask. */
function boxes(mask: Uint8Array, width: number, height: number, skipEdge: boolean, grow: number): Rect[] {
  const { labels, parent } = label(mask, width, height)
  const found: Rect[] = []
  for (const a of measure(labels, parent, width, height)) {
    if (a.count < MIN_AREA * width * height) continue
    if (skipEdge && touchesEdge(a, width, height)) continue
    found.push(toRect(a, width, height, grow))
  }
  return found
}

/** Rows by top edge (frames whose tops are close share a row), left to right inside a row. */
export function readingOrder(rects: Rect[]): Rect[] {
  const ordered = [...rects].sort((a, b) => a.y - b.y || a.x - b.x)
  const rows: Rect[][] = []
  for (const r of ordered) {
    const row = rows.at(-1)
    if (row && Math.abs(r.y - row[0].y) < ROW_TOLERANCE) row.push(r)
    else rows.push([r])
  }
  return rows.flatMap((row) => row.sort((a, b) => a.x - b.x))
}

/** 1 where a pixel is opaque and nearly white. */
function lightMask(data: Pixels['data'], n: number): Uint8Array {
  const light = new Uint8Array(n)
  for (let i = 0; i < n; i++) {
    const p = i * 4
    light[i] = data[p + 3] > 200 && data[p] > 240 && data[p + 1] > 240 && data[p + 2] > 240 ? 1 : 0
  }
  return light
}

/**
 * Detects the frames of a template from its pixels. Larger images are shrunk
 * here; callers that can scale cheaply (a canvas, Skia) may pass them already
 * at `detectSize`.
 */
export function detectFrames(pixels: Pixels, maxSide = DETECT_MAX_SIDE): DetectResult {
  const size = detectSize(pixels.width, pixels.height, maxSide)
  const small = downscale(pixels, size.width, size.height)
  const { width, height, data } = small
  const n = width * height

  const transparent = new Uint8Array(n)
  for (let i = 0; i < n; i++) transparent[i] = data[i * 4 + 3] < 128 ? 1 : 0
  let rects = boxes(transparent, width, height, false, 1)
  if (rects.length) return { mode: 'alpha', frames: readingOrder(rects) }

  rects = boxes(lightMask(data, n), width, height, true, 0)
  return rects.length ? { mode: 'light', frames: readingOrder(rects) } : { mode: 'none', frames: [] }
}
