import type { ClassHint, Job } from './api.ts'

export interface TrialBox {
  class_name: string
  x: number
  y: number
  width: number
  height: number
  score: number
}

export interface TrialPhoto {
  position: number
  width: number
  height: number
  boxes: TrialBox[]
}

// What a trial job found, and how it looked.
export interface TrialResult {
  trial: TrialPhoto[]
  model: string
  // Whose confidences these are.
  key: string
  floor: number
  thresholds: Record<string, number>
  prompts: Record<string, string>
}

export const trialOf = (job: Job | undefined) =>
  Array.isArray(job?.result?.trial) ? (job.result as unknown as TrialResult) : undefined

// The boxes that would be suggested at these thresholds.
export const shownAt = (boxes: TrialBox[], thresholds: Record<string, number>) =>
  boxes.filter((b) => b.score >= (thresholds[b.class_name] ?? 1))

export const countsAt = (photos: TrialPhoto[], thresholds: Record<string, number>) => {
  const counts: Record<string, number> = {}
  for (const box of photos.flatMap((p) => shownAt(p.boxes, thresholds)))
    counts[box.class_name] = (counts[box.class_name] ?? 0) + 1
  return counts
}

// The project's hints with these descriptions and one model's thresholds. Those
// of other models are kept: they are on scales of their own.
export function withChoices(
  hints: Record<string, ClassHint>,
  classes: string[],
  prompts: Record<string, string>,
  key?: string,
  thresholds: Record<string, number> = {},
): Record<string, ClassHint> {
  return Object.fromEntries(
    classes.map((name) => {
      const before = hints[name]?.thresholds ?? {}
      const own = key && thresholds[name] !== undefined ? { [key]: thresholds[name] } : {}
      const aliases = hints[name]?.aliases ?? []
      return [name, { prompt: prompts[name] ?? '', thresholds: { ...before, ...own }, aliases }]
    }),
  )
}
