// Between the API's boxes (image pixels) and Annotorious's rectangle annotations.

export interface Box {
  class_name: string
  x: number
  y: number
  width: number
  height: number
  // Proposed by a model, not yet accepted.
  suggested?: boolean
  // Less sure than usual, and suggested because the photo's labels name it.
  from_label?: boolean
  // A model's confidence, and whether a person has looked since. Read only.
  score?: number | null
  reviewed?: boolean
}

export interface Size {
  width: number
  height: number
}

export interface Rectangle {
  id: string
  bodies: { id: string; annotation: string; purpose: string; value?: string }[]
  target: {
    annotation: string
    selector: {
      type: 'RECTANGLE'
      geometry: {
        x: number
        y: number
        w: number
        h: number
        bounds: { minX: number; minY: number; maxX: number; maxY: number }
      }
    }
  }
}

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high)

export const tag = (id: string, className: string) => ({
  id: `${id}-class`,
  annotation: id,
  purpose: 'tagging',
  value: className,
})

// Kept on the annotation as a body, so moving and resizing leave it in place.
const proposal = (id: string) => ({ id: `${id}-suggested`, annotation: id, purpose: 'suggested' })

export const isSuggested = (annotation: Pick<Rectangle, 'bodies'>) =>
  annotation.bodies.some((body) => body.purpose === 'suggested')

export const withClass = (annotation: Rectangle, className: string): Rectangle => ({
  ...annotation,
  bodies: [tag(annotation.id, className), ...annotation.bodies.filter((b) => b.purpose !== 'tagging')],
})

export const accepted = (annotation: Rectangle): Rectangle => ({
  ...annotation,
  bodies: annotation.bodies.filter((body) => body.purpose !== 'suggested'),
})

export const classOf = (annotation: Pick<Rectangle, 'bodies'>) =>
  annotation.bodies.find((body) => body.purpose === 'tagging')?.value

export function toAnnotation(box: Box, id: string): Rectangle {
  const { x, y, width: w, height: h } = box
  return {
    id,
    bodies: [tag(id, box.class_name), ...(box.suggested ? [proposal(id)] : [])],
    target: {
      annotation: id,
      selector: {
        type: 'RECTANGLE',
        geometry: { x, y, w, h, bounds: { minX: x, minY: y, maxX: x + w, maxY: y + h } },
      },
    },
  }
}

// Whole pixels inside the image. A box with no class yet, or too small to be
// anything but a slip, is left out.
export function toBoxes(annotations: Rectangle[], image: Size, fallback: string): Box[] {
  return annotations.flatMap((annotation) => {
    const { minX, minY, maxX, maxY } = annotation.target.selector.geometry.bounds
    const x = Math.round(clamp(minX, 0, image.width))
    const y = Math.round(clamp(minY, 0, image.height))
    const width = Math.round(clamp(maxX, 0, image.width)) - x
    const height = Math.round(clamp(maxY, 0, image.height)) - y
    if (width < 3 || height < 3) return []
    const box = { class_name: classOf(annotation) ?? fallback, x, y, width, height }
    return [isSuggested(annotation) ? { ...box, suggested: true } : box]
  })
}

// The server's boxes as the canvas would report them back, so that only a real
// change is saved (and suggestions are not accepted by being looked at).
export const asShown = (boxes: Box[], image: Size): Box[] =>
  toBoxes(boxes.map((box, i) => toAnnotation(box, String(i))), image, '')

type Place = Pick<Box, 'x' | 'y' | 'width' | 'height'>

// Intersection over union.
export const overlap = (a: Place, b: Place) => {
  const across = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)
  const down = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y)
  const shared = Math.max(across, 0) * Math.max(down, 0)
  return shared / (a.width * a.height + b.width * b.height - shared)
}

// The place in the list of the box mostly over `place`, or -1.
export const indexOver = (place: Place, boxes: Place[]) => {
  const overlaps = boxes.map((box) => overlap(place, box))
  const most = Math.max(...overlaps, 0)
  return most >= 0.5 ? overlaps.indexOf(most) : -1
}

// The annotation a click means: the smallest box around the point, so one inside
// another can still be picked.
export function hit(annotations: Rectangle[], x: number, y: number): Rectangle | undefined {
  const area = ({ target }: Rectangle) => target.selector.geometry.w * target.selector.geometry.h
  return annotations
    .filter(({ target }) => {
      const { minX, minY, maxX, maxY } = target.selector.geometry.bounds
      return x >= minX && x <= maxX && y >= minY && y <= maxY
    })
    .sort((a, b) => area(a) - area(b))[0]
}

// A box scored below this is worth a second look (the server's REVIEW_BELOW).
export const REVIEW_BELOW = 0.5

// The server's knowledge of a box on screen: the one in the same place, give or
// take rounding. A box that has been changed has none.
export const sameAs = (box: Box, known: Box[]) =>
  known.find(
    (other) =>
      other.class_name === box.class_name &&
      (['x', 'y', 'width', 'height'] as const).every((s) => Math.abs(other[s] - box[s]) <= 1.5),
  )
