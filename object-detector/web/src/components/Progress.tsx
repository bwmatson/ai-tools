import { MINIMUM, GOOD, readiness } from '../readiness.ts'

// A bar filling towards a good number of boxes, with a mark at the minimum.
export function Progress({ boxes, className = 'h-1' }: { boxes: number; className?: string }) {
  const { share, colour, text } = readiness(boxes)
  return (
    <span
      role="meter"
      aria-valuenow={boxes}
      aria-valuemin={0}
      aria-valuemax={GOOD}
      title={`${boxes} labelled boxes: ${text} (minimum ${MINIMUM}, good ${GOOD})`}
      className={`relative block overflow-hidden rounded bg-stone-200 dark:bg-stone-700 ${className}`}
    >
      <span className="block h-full" style={{ width: `${share * 100}%`, background: colour }} />
      <span
        className="absolute inset-y-0 w-0.5 bg-stone-500 dark:bg-stone-300"
        style={{ left: `${(MINIMUM / GOOD) * 100}%` }}
      />
    </span>
  )
}
