/**
 * Choosing the picture size from what the camera itself reports, instead of
 * fixing a ratio. Cameras differ: a phone offers dozens of 4:3 and 16:9 sizes,
 * while the mirror's external camera offers 640×480 and four 16:9 sizes and
 * fails a still at its 4:3 one. So the app asks the camera, prefers its
 * largest (native) ratio at about CAPTURE_SIDE, and moves to the next
 * candidate when captures keep failing.
 */

export type Ratio = '4:3' | '16:9' | '1:1'

export interface PictureChoice {
  /** "1920x1080", as the camera lists it. For a screen choice, the size the preview runs at. */
  size: string
  ratio: Ratio
  /**
   * Not a still capture at all: the app photographs its own live preview. The
   * last resort, for a camera whose stills fail at every size.
   */
  screen?: boolean
  /**
   * Not a still capture: the camera's own raw frames are taken at `size` and
   * made into a JPEG by the app. For a camera whose JPEG still fails but whose
   * frames stream fine (the mirror's: 4K frames work). Tried before `screen`.
   */
  raw?: boolean
}

/** What is remembered for a choice that worked. */
export const rememberedValue = (c: PictureChoice): string => (c.screen ? SCREEN : c.raw ? RAW : c.size)

const SCREEN = 'screen'
const RAW = 'raw'

/** The preview is the picture in screen mode, so it runs at about this long side (the booth's screen). */
const SCREEN_SIDE = 1920

/** Photos are taken at about this long side; larger is wasted memory on the booth. */
export const CAPTURE_SIDE = 2048

/** Failures in a row on one choice before the next is tried. */
export const MAX_FAILURES = 2

const longSide = (c: PictureChoice): number => {
  const p = parseSize(c.size)
  return p ? Math.max(p.w, p.h) : 0
}

export function parseSize(s: string): { w: number; h: number } | null {
  const m = /^(\d+)x(\d+)$/.exec(s.trim())
  return m ? { w: Number(m[1]), h: Number(m[2]) } : null
}

/** The ratio a size has, if it is one the camera view can ask for. */
export function ratioOf(w: number, h: number): Ratio | null {
  const long = Math.max(w, h)
  const short = Math.min(w, h)
  if (short === 0) return null
  const r = long / short
  const near = (x: number) => Math.abs(r - x) < 0.02
  if (near(1)) return '1:1'
  if (near(4 / 3)) return '4:3'
  if (near(16 / 9)) return '16:9'
  return null
}

/**
 * Every picture choice, in the order to try them: the ratios ordered by the
 * largest size each offers, so the camera's native ratio leads, with 1:1 (a
 * crop, not a native shape) last. Within a ratio the smallest size that
 * reaches CAPTURE_SIDE comes first, then the rest nearest to it. Which size a
 * camera's still capture actually works at can't be known from its list (the
 * mirror's camera fails some, and the stock app's 4K works), so all of them
 * are candidates; then the camera's raw frames (`raw`, at the first size), and
 * photographing the preview (`screen`) comes last. What
 * worked before (`remembered`) goes first.
 */
// (`sort` on copies, not `toSorted`: the phone's JavaScript engine lacks the newer array methods.)
export function candidates(sizes: string[], remembered?: string | null): PictureChoice[] {
  const byRatio = new Map<Ratio, { size: string; w: number; h: number }[]>()
  for (const s of sizes) {
    const p = parseSize(s)
    const ratio = p && ratioOf(p.w, p.h)
    if (!p || !ratio) continue
    byRatio.set(ratio, [...(byRatio.get(ratio) ?? []), { size: s.trim(), ...p }])
  }
  const groups = [...byRatio].map(([ratio, list]) => {
    const sorted = [...list].sort((a, b) => a.w * a.h - b.w * b.h)
    const pick = sorted.find((x) => Math.max(x.w, x.h) >= CAPTURE_SIDE) ?? sorted[sorted.length - 1]!
    const away = (x: { w: number; h: number }) => Math.abs(Math.log(Math.max(x.w, x.h) / CAPTURE_SIDE))
    const rest = sorted.filter((x) => x !== pick).sort((a, b) => away(a) - away(b))
    const largest = sorted[sorted.length - 1]!
    return { choices: [pick, ...rest].map((x): PictureChoice => ({ size: x.size, ratio })), rank: ratio === '1:1' ? -1 : largest.w * largest.h }
  })
  const ordered = [...groups].sort((a, b) => b.rank - a.rank).flatMap((g) => g.choices)
  if (ordered.length === 0) return []
  // Screen mode runs the preview at the size nearest the screen's, in the native ratio.
  const native = ordered[0]!.ratio
  const nearest = ordered
    .filter((c) => c.ratio === native)
    .sort((a, b) => Math.abs(longSide(a) - SCREEN_SIDE) - Math.abs(longSide(b) - SCREEN_SIDE))[0]!
  const all: PictureChoice[] = [...ordered, { ...ordered[0]!, raw: true }, { ...nearest, screen: true }]
  // 'screen' was the last resort before raw frames existed: a camera that settled on it gets the raw choice tried first.
  const wanted = remembered === SCREEN ? RAW : remembered
  const known = wanted ? all.find((c) => rememberedValue(c) === wanted) : undefined
  return known ? [known, ...all.filter((c) => c !== known)] : all
}

export interface Plan {
  list: PictureChoice[]
  index: number
  /** Failed captures in a row on the current choice. */
  failures: number
}

/** `failed`: one capture failed (switch after MAX_FAILURES). `unusable`: this size is no good, switch now. */
export type PlanEvent = { type: 'worked' } | { type: 'failed' } | { type: 'unusable' }

export const startPlan = (list: PictureChoice[]): Plan => ({ list, index: 0, failures: 0 })

export const currentChoice = (p: Plan): PictureChoice | undefined => p.list[p.index]

/** A capture worked, or failed; after MAX_FAILURES in a row the next choice is tried (wrapping round). */
export function reducePlan(p: Plan, e: PlanEvent): Plan {
  if (e.type === 'worked') return p.failures === 0 ? p : { ...p, failures: 0 }
  if (p.list.length < 2) return p
  if (e.type === 'unusable') return { ...p, index: (p.index + 1) % p.list.length, failures: 0 }
  const failures = p.failures + 1
  return failures >= MAX_FAILURES ? { ...p, index: (p.index + 1) % p.list.length, failures: 0 } : { ...p, failures }
}
