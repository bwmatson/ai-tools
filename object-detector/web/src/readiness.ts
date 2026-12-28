// How close a class is to having enough boxes to train on. Rules of thumb, not
// limits: training starts with fewer.
export const MINIMUM = 50
export const GOOD = 200

export function readiness(boxes: number) {
  const share = Math.min(boxes / GOOD, 1)
  // Grey short of the minimum, then from yellow (hue 50) to red (0) at GOOD.
  const colour =
    boxes < MINIMUM
      ? '#a8a29e'
      : `hsl(${Math.round(50 * (1 - (share * GOOD - MINIMUM) / (GOOD - MINIMUM)))} 90% 50%)`
  const text =
    boxes < MINIMUM
      ? `${MINIMUM - boxes} more to reach the minimum`
      : boxes < GOOD
        ? `enough to start, ${GOOD - boxes} more for good results`
        : 'plenty'
  return { share, colour, text }
}
