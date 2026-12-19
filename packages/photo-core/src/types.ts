/** A template image: what the frames are laid over. */
export interface Template {
  src: string
  /** Natural size in pixels; the unit `Placement` offsets are in. */
  w: number
  h: number
  name: string
}

export interface Photo {
  id: string
  src: string
  w: number
  h: number
  name: string
}

/** Where a photo sits inside its frame. */
export interface Placement {
  /** 1 = the photo just covers the frame; up to MAX_ZOOM. */
  zoom: number
  /** Offset of the photo's top-left from the frame's top-left, in template pixels (<= 0). */
  px: number
  py: number
}

/** A rectangular region of the template a photo may fill. x/y/w/h are fractions of the template. */
export interface Frame extends Placement {
  id: string
  x: number
  y: number
  w: number
  h: number
  photoId: string | null
}

export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

/**
 * How a template's frames were found: its transparent windows (`alpha`), its
 * plain white areas (`light`), or not at all (`none`).
 */
export type DetectMode = 'alpha' | 'light' | 'none'

export interface DetectResult {
  mode: DetectMode
  /** Bounding boxes as fractions of the template, in reading order. */
  frames: Rect[]
}
