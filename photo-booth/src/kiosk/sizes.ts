/**
 * Guest-screen sizes, from the window alone (dp). The same layout has to work
 * hand-held on a Galaxy S24 (360 × 780 dp) and on the Magic Mirror's 1080 × 1920
 * px screen, read standing about a metre away, at whatever density the mirror
 * reports. So nothing is a fixed size: everything scales from a phone baseline,
 * and a touch target never drops below Android's 48 dp minimum.
 */

export interface Window {
  width: number
  height: number
}

export interface KioskSizes {
  /** How much bigger than the S24 baseline this window is (1 on the S24). */
  scale: number
  /** Body text, in dp. */
  text: number
  /** Screen titles. */
  title: number
  /** The countdown digit: 30% of the window height. */
  countdown: number
  /** The smallest touch target. */
  target: number
  /** Height of the main action ("Touch to start", "Send"). */
  primary: number
  /** Outer padding. */
  gutter: number
}

/** The S24 at Samsung's default display size: what a scale of 1 means. */
export const BASELINE: Window = { width: 360, height: 780 }
export const MIN_TARGET_DP = 48

export function kioskSizes({ width, height }: Window): KioskSizes {
  const scale = Math.max(0.75, Math.min(width / BASELINE.width, height / BASELINE.height))
  return {
    scale,
    text: Math.round(18 * scale),
    title: Math.round(28 * scale),
    countdown: Math.round(height * 0.3),
    target: Math.max(MIN_TARGET_DP, Math.round(56 * scale)),
    primary: Math.max(MIN_TARGET_DP, Math.round(Math.max(72 * scale, height * 0.09))),
    gutter: Math.round(16 * scale),
  }
}
