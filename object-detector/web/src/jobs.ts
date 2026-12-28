import { useCallback, useEffect, useState } from 'react'
import { api, type Job } from './api.ts'

// A project's jobs, newest first, and whether a worker is there to run them.
export function useJobs(projectId: number) {
  const [jobs, setJobs] = useState<Job[]>([])
  const [worker, setWorker] = useState(true)

  const refresh = useCallback(
    () =>
      Promise.all([api.jobs(), api.worker()]).then(
        ([all, { running }]) => {
          setJobs(all.filter((j) => j.params.project_id === projectId))
          setWorker(running)
        },
        // The app restarting: the next round tries again.
        () => {},
      ),
    [projectId],
  )

  useEffect(() => {
    void refresh()
    const timer = window.setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [refresh])

  return { jobs, worker, refresh }
}

export const active = (job: Job) => job.status === 'queued' || job.status === 'running'
