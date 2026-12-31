import type { Around, ImageRecord, Job, Project } from '../../api.ts'
import { active } from '../../jobs.ts'
import type { FileStatus } from '../../drafts.ts'
import { whereabouts } from '../../modes.ts'
import { button, muted } from '../../styles.ts'
import { inMode } from './actions.ts'

// The job that is running, or ran last.
function JobLink({ job, worker }: { job: Job; worker: boolean }) {
  const running = job.status === 'running'
  const unwatched = !worker && active(job)
  return (
    <a
      className={`rounded px-2 text-sm ${unwatched ? 'bg-amber-100 dark:bg-amber-950' : 'bg-stone-200 dark:bg-stone-800'}`}
      href={`#/jobs/${job.id}`}
    >
      {job.kind}: {job.status}
      {running && job.message && `, ${job.message}`}
      {running && job.progress != null && ` (${Math.round(job.progress * 100)}%)`}
      {unwatched && ' (nothing to run it)'}
    </a>
  )
}

// Whether the boxes are confirmed, and whether the files have them.
function Filed({ draft, done, files }: { draft: boolean; done: boolean; files: FileStatus | undefined }) {
  return (
    <>
      {(draft || done) && (
        <span
          className={`rounded px-2 text-sm ${draft ? 'bg-amber-100 dark:bg-amber-950' : 'bg-green-100 dark:bg-green-950'}`}
        >
          {draft ? 'Draft' : 'Confirmed'}
        </span>
      )}
      {files && (
        <span className={`text-sm ${files.failed ? 'text-red-700 dark:text-red-400' : muted}`}>
          {files.text}
        </span>
      )}
    </>
  )
}

const suggestLabel = (suggesting: boolean, project: Project | undefined) => {
  if (suggesting) return 'Suggesting…'
  return inMode(project) ? 'Suggest boxes in this mode' : 'Suggest boxes'
}

export function Header({
  projectId,
  project,
  around,
  image,
  job,
  worker,
  suggesting,
  onSuggest,
  draft,
  done,
  files,
  status,
}: {
  projectId: number
  project: Project | undefined
  around: Around | undefined
  image: ImageRecord | undefined
  job: Job | undefined
  worker: boolean
  suggesting: boolean
  onSuggest: () => void
  draft: boolean
  done: boolean
  files: FileStatus | undefined
  status: string
}) {
  return (
    <header className="flex flex-wrap items-center gap-2">
      <a className="underline" href="#/">
        Projects
      </a>
      <strong>{project?.name}</strong>
      <span className={muted}>{project && whereabouts(project, around)}</span>
      <a className="underline" href={`#/models?project=${projectId}`}>
        Models
      </a>
      <button className={button} disabled={suggesting} onClick={onSuggest}>
        {suggestLabel(suggesting, project)}
      </button>
      {job && <JobLink job={job} worker={worker} />}
      <span className={`truncate ${muted}`}>{image?.path}</span>
      <Filed draft={draft} done={done} files={files} />
      <span className="ml-auto" role="status">
        {status}
      </span>
    </header>
  )
}
