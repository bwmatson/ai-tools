import { coverScale } from 'photo-core'
import { loadImage } from './images.ts'
import type { Frame, Photo, Template } from 'photo-core'

const MAX_SIDE = 6000

/** Renders the template and its photos at the template's own resolution (capped at 6000 px). */
export async function renderPng(
  template: Template,
  frames: Frame[],
  photos: Photo[],
  templateOnTop: boolean,
): Promise<{ blob: Blob; width: number; height: number }> {
  const { w: W, h: H } = template
  const scale = Math.min(1, MAX_SIDE / Math.max(W, H))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(W * scale)
  canvas.height = Math.round(H * scale)
  const ctx = canvas.getContext('2d')!
  ctx.scale(scale, scale)

  const [tplImg, items] = await Promise.all([
    loadImage(template.src),
    Promise.all(
      frames.flatMap((frame) => {
        const photo = photos.find((p) => p.id === frame.photoId)
        return photo ? [loadImage(photo.src).then((img) => ({ frame, photo, img }))] : []
      }),
    ),
  ])
  const drawPhotos = () => {
    for (const { frame, photo, img } of items) {
      const fx = frame.x * W
      const fy = frame.y * H
      const s = coverScale(frame, photo, template) * frame.zoom
      ctx.save()
      ctx.beginPath()
      ctx.rect(fx, fy, frame.w * W, frame.h * H)
      ctx.clip()
      ctx.drawImage(img, fx + frame.px, fy + frame.py, photo.w * s, photo.h * s)
      ctx.restore()
    }
  }
  if (templateOnTop) {
    drawPhotos()
    ctx.drawImage(tplImg, 0, 0, W, H)
  } else {
    ctx.drawImage(tplImg, 0, 0, W, H)
    drawPhotos()
  }
  const blob = await new Promise<Blob>((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('Export failed in this browser.'))), 'image/png'),
  )
  return { blob, width: canvas.width, height: canvas.height }
}

export function download(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
}

/** True when the browser can put an image on the clipboard (it needs a secure context: https or localhost). */
export function canCopyImage(): boolean {
  return typeof ClipboardItem !== 'undefined' && !!navigator.clipboard?.write
}

/** Takes the blob as a promise: Safari only allows the write inside the click, so the render finishes after it starts. */
export async function copyPng(blob: Promise<Blob>): Promise<void> {
  await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
}
