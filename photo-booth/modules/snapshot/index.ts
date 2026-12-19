import { requireNativeModule } from 'expo'

const Native = requireNativeModule<{
  grab(x: number, y: number, width: number, height: number, quality: number, uri: string): Promise<{ width: number; height: number }>
}>('Snapshot')

/** A region of the window, in pixels. */
export interface Region {
  x: number
  y: number
  width: number
  height: number
}

/**
 * Copies `region` of what is on screen into a JPEG at `uri` (file://), and
 * returns its size in pixels (the region, clipped to the window).
 */
export function grab(region: Region, uri: string, quality = 90): Promise<{ width: number; height: number }> {
  return Native.grab(Math.round(region.x), Math.round(region.y), Math.round(region.width), Math.round(region.height), quality, uri)
}
