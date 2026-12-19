/**
 * An event's settings: everything Setup asks for, saved so the next event can
 * start from it. Pure types and rules; the store (store.ts) persists them.
 */
import type { DetectMode, Rect } from 'photo-core'

/**
 * `countdown`: the camera takes each photo after a countdown. `manual`
 * ("Manual capture"): the guest touches to take each photo. `select`
 * ("Manual select"): the guest fills the frames from Photos or Drive/files;
 * the camera is kept for retakes. `manual` keeps its stored name so saved
 * events still load.
 */
export type CaptureMode = 'countdown' | 'manual' | 'select'
export type CameraFacing = 'front' | 'back'

/** A template as an event keeps it: its own copy of the PNG, and the frames found in it. */
export interface TemplateInfo {
  /** file:// URI of the PNG: the event's copy once saved, the picked file before. */
  file: string
  /** The name it was picked under, for display. */
  name: string
  width: number
  height: number
  detectMode: DetectMode
  frames: Rect[]
}

export interface EventSettings {
  name: string
  template: TemplateInfo | null
  camera: CameraFacing
  mode: CaptureMode
  /** Countdown before each photo (and before a retake in select mode); kept while manual capture is chosen, so switching back restores it. */
  countdownSeconds: number
  /** How long each photo is shown after it's taken, in both modes. */
  showSeconds: number
  /** The sending account; null until one is chosen. */
  accountId: string | null
  subject: string
  body: string
}

export interface EventConfig extends EventSettings {
  id: string
  createdAt: number
  lastUsedAt: number
}

export const SECONDS_MIN = 1
export const SECONDS_MAX = 15

export const DEFAULT_SETTINGS: EventSettings = {
  name: '',
  template: null,
  camera: 'front',
  mode: 'countdown',
  countdownSeconds: 5,
  showSeconds: 5,
  accountId: null,
  subject: 'Your photo booth pictures',
  body: 'Thanks for celebrating with us! Your photos are attached.',
}

/** How a mode reads in lists: "countdown 5s", "manual capture", "manual select". */
export function modeLabel(e: Pick<EventSettings, 'mode' | 'countdownSeconds'>): string {
  if (e.mode === 'countdown') return `countdown ${e.countdownSeconds}s`
  return e.mode === 'select' ? 'manual select' : 'manual capture'
}

export function clampSeconds(n: number): number {
  return Math.min(SECONDS_MAX, Math.max(SECONDS_MIN, Math.round(n)))
}

/** The settings of `event`, without its identity: what Setup's form holds. */
export function settingsOf(event: EventConfig): EventSettings {
  const { id: _id, createdAt: _c, lastUsedAt: _l, ...settings } = event
  return settings
}

/**
 * A new event starts from the last one used (camera, mode, timers, account,
 * message), with no name and no template: those belong to the event.
 */
export function newEventSettings(lastUsed: EventSettings | null): EventSettings {
  return lastUsed ? { ...lastUsed, name: '', template: null } : { ...DEFAULT_SETTINGS }
}

export type StartProblem = 'name' | 'template' | 'frames' | 'account'

/**
 * Why Start is disabled, or null when the event can start. `accountIds`: the
 * saved accounts, since an event's account may have been deleted since.
 */
export function startProblem(s: EventSettings, accountIds: readonly string[]): StartProblem | null {
  if (!s.name.trim()) return 'name'
  if (!s.template) return 'template'
  if (!s.template.frames.length) return 'frames'
  if (!s.accountId || !accountIds.includes(s.accountId)) return 'account'
  return null
}

/** "Smith Wedding (copy)", then "(copy 2)", … — the first name no event has (names ignore case). */
export function copyName(name: string, taken: readonly string[]): string {
  const used = new Set(taken.map((t) => t.trim().toLowerCase()))
  const base = `${name.trim()} (copy)`
  if (!used.has(base.toLowerCase())) return base
  for (let n = 2; ; n++) {
    const candidate = `${name.trim()} (copy ${n})`
    if (!used.has(candidate.toLowerCase())) return candidate
  }
}
