import type { RefObject } from 'react'
import { button } from '../../styles.ts'
import type { Controls } from '../Canvas.tsx'

// Suggestions waiting to be accepted or thrown away.
export function Suggestions({ count, controls }: { count: number; controls: RefObject<Controls | undefined> }) {
  return (
    <div className="flex items-center gap-2 rounded bg-amber-100 px-3 py-1 dark:bg-amber-950">
      {count} suggested {count === 1 ? 'box' : 'boxes'}, dashed. Accept the right ones
      with ✓ and fix or delete the rest; the photo can't be confirmed until none are left.
      <button
        className={`${button} ml-auto`}
        onClick={() => controls.current?.accept(controls.current.suggestions())}
      >
        Accept all
      </button>
      <button
        className={button}
        onClick={() => controls.current?.suggestions().forEach((id) => controls.current?.remove(id))}
      >
        Discard all
      </button>
    </div>
  )
}

export function MissingWarning({ missing }: { missing: string[] }) {
  return (
    <div role="alert" className="rounded bg-amber-100 px-3 py-1 dark:bg-amber-950">
      The labels say <strong>{missing.join(', ')}</strong>, with no box. Draw it, say it is not
      there, or press the button (or c) again to confirm without: it stays under{' '}
      <em>Missing a label</em>.
    </div>
  )
}

export function Unreadable({
  error,
  onRetry,
  onLabelAgain,
}: {
  error: string
  onRetry: () => void
  onLabelAgain: () => void
}) {
  return (
    <div role="alert" className="m-4 space-y-2 rounded bg-red-100 p-3 text-red-800 dark:bg-red-950 dark:text-red-200">
      <p>
        This photo is labelled, but its boxes are only in files and can't be read:{' '}
        {error}.
      </p>
      <p>Put the file back and try again, or give those boxes up and label it again.</p>
      <button className={button} onClick={onRetry}>
        Try again
      </button>{' '}
      <button className={button} onClick={onLabelAgain}>
        Label it again
      </button>
    </div>
  )
}
