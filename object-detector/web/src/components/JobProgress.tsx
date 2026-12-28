import type { Job } from '../api.ts'
import { active } from '../jobs.ts'

// How far an active job is. A running one that can't tell pulses; a queued one is empty.
export function JobProgress({ job, className = 'h-2' }: { job: Job; className?: string }) {
  if (!active(job)) return null
  const running = job.status === 'running'
  const known = running && job.progress != null
  return (
    <span className="flex items-center gap-2">
      <span
        role="progressbar"
        aria-label={`Job ${job.id}`}
        aria-valuenow={known ? Math.round(job.progress! * 100) : undefined}
        className={`block grow overflow-hidden rounded bg-stone-200 dark:bg-stone-700 ${className}`}
      >
        <span
          className={`block h-full bg-sky-500 ${running && !known ? 'animate-pulse' : ''}`}
          style={{ width: known ? `${job.progress! * 100}%` : running ? '100%' : 0 }}
        />
      </span>
      <span className="w-20 text-right text-xs text-stone-500 dark:text-stone-400">
        {known ? `${Math.round(job.progress! * 100)}%` : running ? 'working' : 'waiting'}
      </span>
    </span>
  )
}
