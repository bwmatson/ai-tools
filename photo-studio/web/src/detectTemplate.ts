import { detectFrames, detectSize, type DetectResult } from 'photo-core'

/**
 * Finds a template's frames in the browser: draws it at detection size and
 * hands the pixels to photo-core's detector (the same code photo-booth runs).
 */
export async function detectTemplate(template: Blob): Promise<DetectResult> {
  const bitmap = await createImageBitmap(template)
  try {
    const { width, height } = detectSize(bitmap.width, bitmap.height)
    const canvas = new OffscreenCanvas(width, height)
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    if (!ctx) throw new Error('Canvas is not available')
    // Smoothing averages the shrunk pixels, as photo-core's own downscale would.
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(bitmap, 0, 0, width, height)
    return detectFrames(ctx.getImageData(0, 0, width, height))
  } finally {
    bitmap.close()
  }
}
