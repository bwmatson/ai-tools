import type { Job } from '../api.ts'
import { active } from '../jobs.ts'

// The bar's width and its words. `done` is null when the job can't tell.
function shownAs(running: boolean, done: number | null) {
  if (done != null) return { width: `${done * 100}%`, text: `${Math.round(done * 100)}%` }
  return running ? { width: '100%', text: 'working' } : { width: 0, text: 'waiting' }
}

// How far an active job is. A running one that can't tell pulses; a queued one is empty.
export function JobProgress({ job, className = 'h-2' }: { job: Job; className?: string }) {
  if (!active(job)) return null
  const running = job.status === 'running'
  const done = running ? job.progress : null
  const known = done != null
  const { width, text } = shownAs(running, done)
  return (
    <span className="flex items-center gap-2">
      <span
        role="progressbar"
        aria-label={`Job ${job.id}`}
        aria-valuenow={known ? Math.round(done * 100) : undefined}
        className={`block grow overflow-hidden rounded bg-stone-200 dark:bg-stone-700 ${className}`}
      >
        <span
          className={`block h-full bg-sky-500 ${running && !known ? 'animate-pulse' : ''}`}
          style={{ width }}
        />
      </span>
      <span className="w-20 text-right text-xs text-stone-500 dark:text-stone-400">
        {text}
      </span>
    </span>
  )
}
