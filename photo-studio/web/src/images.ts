import type { Photo } from 'photo-core'

let counter = 0
export function uid(prefix: string): string {
  counter += 1
  return `${prefix}${counter}`
}

export function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('The image could not be read'))
    img.src = src
  })
}

export async function photoFromFile(file: File): Promise<Photo> {
  const src = URL.createObjectURL(file)
  const img = await loadImage(src)
  return { id: uid('p'), src, w: img.naturalWidth, h: img.naturalHeight, name: file.name || 'Photo' }
}

export function imageFiles(list: FileList | null | undefined): File[] {
  return Array.from(list ?? []).filter((f) => f.type.startsWith('image/'))
}

function canvasBlob(canvas: HTMLCanvasElement, type: string, quality?: number): Promise<Blob> {
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('Could not encode the image'))), type, quality),
  )
}

/** A template with three transparent windows, drawn here so the app has something to start from. */
export async function sampleTemplate(): Promise<Blob> {
  const c = document.createElement('canvas')
  c.width = 1200
  c.height = 800
  const x = c.getContext('2d')!
  x.fillStyle = '#F1ECE2'
  x.fillRect(0, 0, 1200, 800)
  x.strokeStyle = '#1C1C1A'
  x.lineWidth = 2
  x.strokeRect(24, 24, 1152, 752)
  x.globalCompositeOperation = 'destination-out'
  for (const [hx, hy, hw, hh] of [
    [64, 64, 640, 612],
    [744, 64, 392, 290],
    [744, 386, 392, 290],
  ]) {
    x.beginPath()
    x.roundRect(hx, hy, hw, hh, 16)
    x.fill()
  }
  x.globalCompositeOperation = 'source-over'
  x.fillStyle = '#1C1C1A'
  x.font = '600 28px Inter, system-ui, sans-serif'
  x.fillText('Sample template', 64, 724)
  x.fillStyle = '#5F5F58'
  x.font = '400 19px Inter, system-ui, sans-serif'
  x.fillText('Its transparent windows are detected as photo frames', 64, 756)
  return canvasBlob(c, 'image/png')
}

async function samplePhoto(w: number, h: number, pal: string[], name: string): Promise<Photo> {
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  const x = c.getContext('2d')!
  const g = x.createLinearGradient(0, 0, 0, h)
  g.addColorStop(0, pal[0])
  g.addColorStop(1, pal[1])
  x.fillStyle = g
  x.fillRect(0, 0, w, h)
  x.fillStyle = pal[2]
  x.beginPath()
  x.arc(w * 0.68, h * 0.34, Math.min(w, h) * 0.11, 0, Math.PI * 2)
  x.fill()
  const ridge = (base: number, amp: number, col: string, seed: number) => {
    x.fillStyle = col
    x.beginPath()
    x.moveTo(0, h)
    for (let i = 0; i <= 24; i++) x.lineTo((i / 24) * w, h * base - Math.abs(Math.sin(i * 0.9 + seed)) * h * amp)
    x.lineTo(w, h)
    x.closePath()
    x.fill()
  }
  ridge(0.72, 0.18, pal[3], 1)
  ridge(0.86, 0.12, pal[4], 2.3)
  const blob = await canvasBlob(c, 'image/jpeg', 0.9)
  return { id: uid('p'), src: URL.createObjectURL(blob), w, h, name }
}

export function samplePhotos(): Promise<Photo[]> {
  return Promise.all([
    samplePhoto(1600, 1000, ['#F7C59F', '#EF8A62', '#FFF3B0', '#7A4E7E', '#3B2C4A'], 'Sample landscape'),
    samplePhoto(1000, 1500, ['#A8DADC', '#457B9D', '#F1FAEE', '#1D3557', '#0B1A2E'], 'Sample portrait'),
    samplePhoto(1200, 1200, ['#E9F5DB', '#B5C99A', '#FEFAE0', '#718355', '#3A4A2A'], 'Sample square'),
  ])
}

/** What a drop or paste carried: image files, or (an image dragged from another web page) its URL. */
export interface Payload {
  files: File[]
  url: string | null
}

/** Reads a DataTransfer synchronously — it is emptied once the event handler returns. */
export function readTransfer(dt: DataTransfer | null): Payload {
  if (!dt) return { files: [], url: null }
  const files = imageFiles(dt.files)
  const uri = dt.getData('text/uri-list').split('\n').find((l) => l && !l.startsWith('#'))
  return { files, url: files.length ? null : (uri?.trim() ?? null) }
}

/** The payload's images as files: the files themselves, or the URL fetched (which the other site's CORS rules may refuse). */
export async function resolvePayload(payload: Payload): Promise<File[]> {
  if (payload.files.length || !payload.url) return payload.files
  const response = await fetch(payload.url)
  const blob = await response.blob()
  if (!blob.type.startsWith('image/')) throw new Error('That link is not an image')
  const name = new URL(payload.url).pathname.split('/').pop() || 'Image'
  return [new File([blob], name, { type: blob.type })]
}

/** True when the browser lets a page read the clipboard on demand (https or localhost). */
export function canReadClipboard(): boolean {
  return !!navigator.clipboard?.read
}

/** The images on the clipboard, as files. Asks the browser's permission the first time. */
export async function readClipboardImages(): Promise<File[]> {
  const files: File[] = []
  for (const item of await navigator.clipboard.read()) {
    const type = item.types.find((t) => t.startsWith('image/'))
    if (type) files.push(new File([await item.getType(type)], 'Pasted image', { type }))
  }
  return files
}
