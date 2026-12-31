import type { Project, Saved } from '../api.ts'

const button = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-3 py-1 hover:bg-stone-50 dark:hover:bg-stone-700 disabled:opacity-40'
const SHOWN = 20

function Added({ saved }: { saved: Saved | undefined }) {
  if (!saved || saved.created + saved.updated <= 0) return null
  return (
    <p role="status">
      Read from the files: {saved.created} photos added to the database, {saved.updated} updated.
    </p>
  )
}

// The photos whose files couldn't be read, the first few by name.
function Unread({ projectId, unread }: { projectId: number; unread: Saved['unread'] }) {
  return (
    <ul className="max-h-40 overflow-auto">
      {unread.slice(0, SHOWN).map((photo) => (
        <li key={photo.position}>
          <a className="underline" href={`#/project/${projectId}/${photo.position}`}>
            {photo.path}
          </a>
          : {photo.error}
        </li>
      ))}
      {unread.length > SHOWN && <li>and {unread.length - SHOWN} more</li>}
    </ul>
  )
}

// How bringing the files' boxes into the database went, and what is left to do.
export function Synced({
  project,
  saved,
  onAgain,
}: {
  project: Project
  saved: Saved | undefined
  onAgain: () => void
}) {
  const { db } = project.saving.to
  const unread = saved?.unread ?? []
  return (
    <div className="space-y-2 text-sm">
      <Added saved={saved} />
      {!db && project.done > 0 && (
        <p className="text-stone-500 dark:text-stone-400">
          {project.in_files} of {project.done} labelled photos are only in files so far.
        </p>
      )}
      {db && project.in_files > 0 && (
        <div role="alert" className="space-y-1 rounded bg-amber-100 p-2 dark:bg-amber-950">
          <p>{project.in_files} labelled photos couldn't be read from their files, and are still only there.</p>
          {!!saved?.classes.length && <p>Add these classes first: {saved.classes.join(', ')}.</p>}
          <Unread projectId={project.id} unread={unread} />
          <button className={button} onClick={onAgain}>
            Try again
          </button>
        </div>
      )}
    </div>
  )
}
