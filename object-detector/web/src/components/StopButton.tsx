import { useState } from 'react'
import { api, type Job } from '../api.ts'
import { active } from '../jobs.ts'

// Stops a job that is waiting or running. The page's next look shows it stopped.
export function StopButton({ job, onStopped }: { job: Job; onStopped?: (job: Job) => void }) {
  const [problem, setProblem] = useState('')
  const [sent, setSent] = useState(false)
  if (!active(job)) return null
  return (
    <>
      <button
        className="rounded border border-red-300 px-2 text-sm text-red-700 hover:bg-red-50 disabled:opacity-40 dark:border-red-800 dark:text-red-300 dark:hover:bg-red-950"
        disabled={sent}
        onClick={() => {
          setSent(true)
          api.cancel(job.id).then(
            (stopped) => onStopped?.(stopped),
            (e: Error) => {
              setSent(false)
              setProblem(e.message)
            },
          )
        }}
      >
        Stop
      </button>
      {problem && <span className="text-sm text-red-700 dark:text-red-400">{problem}</span>}
    </>
  )
}
