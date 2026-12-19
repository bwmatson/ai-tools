// The picture's size: pure, so it can be tested without Skia.
export const MAX_OUTPUT_SIDE = 3000
export const JPEG_QUALITY = 90

/** Output size for a template of this size: its own, scaled down to MAX_OUTPUT_SIDE if larger. */
export function outputSize(tpl: { w: number; h: number }): { w: number; h: number; scale: number } {
  const scale = Math.min(1, MAX_OUTPUT_SIDE / Math.max(tpl.w, tpl.h))
  return { w: Math.round(tpl.w * scale), h: Math.round(tpl.h * scale), scale }
}
