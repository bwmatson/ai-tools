import { useEffect, useRef, useState } from 'react'
import type { Draft } from '../drafts.ts'

const button = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-3 py-1 hover:bg-stone-50 dark:hover:bg-stone-700 disabled:opacity-40'
const primary = 'rounded bg-stone-800 px-3 py-1 text-white dark:bg-stone-200 dark:text-stone-900 disabled:opacity-40'

// Asked on the way out of a photo whose boxes aren't confirmed.
export function LeaveDraft({
  draft,
  onLeave,
  onStay,
}: {
  draft: Draft
  onLeave: () => void
  onStay: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => dialog.current?.showModal(), [])
  const confirm = async () => {
    setBusy(true)
    // What went wrong is said on the photo's page.
    if (await draft.confirm()) onLeave()
    else onStay()
  }
  return (
    <dialog
      ref={dialog}
      aria-labelledby="leave-draft"
      className="m-auto max-w-lg space-y-3 rounded border border-stone-300 bg-white p-4 text-inherit backdrop:bg-black/50 dark:border-stone-600 dark:bg-stone-900"
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) onStay()
      }}
    >
      <h2 id="leave-draft" className="text-lg font-semibold">
        This photo isn't confirmed
      </h2>
      <p>Its boxes are kept as a draft. They are not trained on or exported until you confirm them.</p>
      {draft.whyNot && <p className="text-stone-500 dark:text-stone-400">{draft.whyNot} to confirm it.</p>}
      {draft.missing.length > 0 && (
        <p>
          Its labels also say <strong>{draft.missing.join(', ')}</strong>, which has no box.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <button className={primary} autoFocus={!draft.whyNot} disabled={busy || !!draft.whyNot} onClick={confirm}>
          Confirm and continue
        </button>
        <button className={button} disabled={busy} onClick={onLeave}>
          Continue without confirming
        </button>
        <button className={button} disabled={busy} onClick={onStay}>
          Stay
        </button>
      </div>
    </dialog>
  )
}
