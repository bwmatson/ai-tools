/**
 * A booth session as a pure state machine: one photo per frame, then review.
 *
 *   countdown mode: [countdown → capture → show] × N → review
 *   manual capture: [wait for shutter → capture → show] × N → review
 *   manual select:  review at once, the guest picks each photo; only a retake uses the camera
 *
 * Time arrives as `tick` events (one per second), so the machine is tested
 * without timers. A session never ends by itself: no timeout discards it. It
 * ends only by `finish` (sent) or a confirmed quit.
 */
import type { CaptureMode } from '../events/config.ts'

export type Phase =
  | 'countdown' // counting down to the next photo
  | 'waiting' // manual mode: waiting for the shutter
  | 'capturing' // the camera is taking the photo
  | 'showing' // the photo just taken is on screen
  | 'review' // all photos taken
  | 'ended' // quit confirmed or sent

export interface Session {
  phase: Phase
  mode: CaptureMode
  countdownSeconds: number
  showSeconds: number
  /** Number of frames in the template. */
  total: number
  /** The frame being shot (0-based); in `review`, the frame last shot. */
  index: number
  /** One photo URI per frame, null until taken. */
  photos: (string | null)[]
  /** Seconds left in the countdown or the show. */
  remaining: number
  /** A retake of one frame in progress; after it the session returns to review. */
  retake: number | null
  /** The quit dialog is open: the clock is paused. */
  confirmingQuit: boolean
}

export type SessionEvent =
  | { type: 'tick' }
  | { type: 'shutter' }
  | { type: 'captured'; uri: string }
  | { type: 'captureFailed' }
  | { type: 'retake'; frame: number }
  /** A photo chosen from Photos or Drive/files for a frame (any mode, at review). */
  | { type: 'picked'; frame: number; uri: string }
  | { type: 'askQuit' }
  | { type: 'keepGoing' }
  | { type: 'quit' }
  | { type: 'finish' }

export function startSession(mode: CaptureMode, total: number, countdownSeconds: number, showSeconds: number): Session {
  return {
    mode,
    total,
    countdownSeconds,
    showSeconds,
    index: 0,
    photos: Array<string | null>(total).fill(null),
    retake: null,
    confirmingQuit: false,
    ...(mode === 'select' ? { phase: 'review' as const, remaining: 0 } : beginShot(mode, countdownSeconds)),
  }
}

function beginShot(mode: CaptureMode, countdownSeconds: number): Pick<Session, 'phase' | 'remaining'> {
  // A retake in select mode counts down too: there is no shutter button to wait for.
  return mode !== 'manual' ? { phase: 'countdown', remaining: countdownSeconds } : { phase: 'waiting', remaining: 0 }
}

type Handlers<T extends SessionEvent['type']> = {
  [K in T]: (s: Session, e: Extract<SessionEvent, { type: K }>) => Session
}

/** Quitting and finishing, heard even while the quit dialog is open. */
const leaving: Handlers<'askQuit' | 'keepGoing' | 'quit' | 'finish'> = {
  askQuit: (s) => ({ ...s, confirmingQuit: true }),
  keepGoing: (s) => ({ ...s, confirmingQuit: false }),
  quit: (s) => (s.confirmingQuit ? { ...s, phase: 'ended', confirmingQuit: false } : s),
  finish: (s) => (s.phase === 'review' ? { ...s, phase: 'ended' } : s),
}

/** Everything the quit dialog pauses. */
const shooting: Handlers<Exclude<SessionEvent['type'], keyof typeof leaving>> = {
  tick,
  shutter: (s) => (s.phase === 'waiting' ? { ...s, phase: 'capturing' } : s),
  captured,
  // Try the same frame again, in the same mode; nothing is lost.
  captureFailed: (s) => (s.phase === 'capturing' ? { ...s, ...beginShot(s.mode, s.countdownSeconds) } : s),
  retake: (s, e) =>
    s.phase === 'review' && hasFrame(s, e.frame)
      ? { ...s, index: e.frame, retake: e.frame, ...beginShot(s.mode, s.countdownSeconds) }
      : s,
  picked,
}

type Handler = (s: Session, e: SessionEvent) => Session

export function reduceSession(s: Session, e: SessionEvent): Session {
  if (s.phase === 'ended') return s
  const leave = (leaving as Partial<Record<string, Handler>>)[e.type]
  if (leave) return leave(s, e)

  // The quit dialog pauses everything else.
  if (s.confirmingQuit) return s

  const shoot = (shooting as Partial<Record<string, Handler>>)[e.type]
  return shoot ? shoot(s, e) : s
}

const hasFrame = (s: Session, frame: number) => frame >= 0 && frame < s.total

function tick(s: Session): Session {
  if (s.phase !== 'countdown' && s.phase !== 'showing') return s
  if (s.remaining > 1) return { ...s, remaining: s.remaining - 1 }
  return s.phase === 'countdown' ? { ...s, phase: 'capturing', remaining: 0 } : afterShow(s)
}

function captured(s: Session, e: { uri: string }): Session {
  if (s.phase !== 'capturing') return s
  const photos = s.photos.slice()
  photos[s.index] = e.uri
  return { ...s, photos, phase: 'showing', remaining: s.showSeconds }
}

function picked(s: Session, e: { frame: number; uri: string }): Session {
  if (s.phase !== 'review' || !hasFrame(s, e.frame)) return s
  return { ...s, index: e.frame, photos: s.photos.map((p, i) => (i === e.frame ? e.uri : p)) }
}

function afterShow(s: Session): Session {
  if (s.retake !== null || s.index >= s.total - 1) return { ...s, phase: 'review', remaining: 0, retake: null }
  return { ...s, index: s.index + 1, ...beginShot(s.mode, s.countdownSeconds) }
}

/**
 * A saved session picked up again after the app was closed. A photo already
 * taken is kept; whatever was in progress starts that step over: a countdown
 * from the top, a capture that never finished as a fresh shot, and a photo
 * that was on show moves on. Never ends the session, and never drops a photo.
 */
export function restoreSession(s: Session): Session {
  const base = { ...s, confirmingQuit: false }
  switch (s.phase) {
    case 'countdown':
    case 'waiting':
    case 'capturing':
      return { ...base, ...beginShot(s.mode, s.countdownSeconds) }
    case 'showing':
      return afterShow({ ...base, remaining: 0 })
    default:
      return base
  }
}
