import type { ReactNode } from 'react'
import type { Job } from '../api.ts'
import { JobProgress } from './JobProgress.tsx'
import { StopButton } from './StopButton.tsx'

export const waitingUntil = (job: Job) =>
  job.status === 'queued' && job.not_before
    ? `tries again at ${new Date(job.not_before).toLocaleTimeString()}`
    : ''

// One job in a list: what it is, where it stands, and a link to its page.
export function JobRow({
  job,
  project,
  children,
}: {
  job: Job
  project?: string
  children?: ReactNode
}) {
  return (
    <li className="space-y-1 rounded bg-white px-2 py-1 dark:bg-stone-800">
      <div className="flex flex-wrap items-center gap-2">
        <a className="font-medium underline" href={`#/jobs/${job.id}`}>
          #{job.id} {job.kind}
        </a>
        {project && <span>{project}</span>}
        <span className="text-xs text-stone-500 dark:text-stone-400">
          {new Date(job.created_at).toLocaleString()}
        </span>
        <span
          className={
            job.status === 'failed'
              ? 'text-red-700 dark:text-red-400'
              : 'text-stone-500 dark:text-stone-400'
          }
        >
          {job.status}
          {job.status !== 'done' && job.message && `: ${job.message}`}
          {waitingUntil(job) && ` (${waitingUntil(job)})`}
        </span>
        {children}
        <StopButton job={job} />
      </div>
      <JobProgress job={job} />
    </li>
  )
}
