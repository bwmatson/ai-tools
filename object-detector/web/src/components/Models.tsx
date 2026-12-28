import { useEffect, useState } from 'react'
import { api, type Job, type Project } from '../api.ts'
import { withProject } from '../route.ts'
import { Progress } from './Progress.tsx'
import { ProjectFilter } from './ProjectFilter.tsx'
import { ProjectModel } from './ProjectModel.tsx'

const muted = 'text-stone-500 dark:text-stone-400'

// The version last made champion from here.
const championOf = (jobs: Job[], projectId: number) =>
  jobs.find((j) => j.kind === 'promote' && j.status === 'done' && j.params.project_id === projectId)
    ?.result?.champion

// Training and tuning: every project at a glance, or one in full.
export function Models({ projectId }: { projectId: number | undefined }) {
  const [projects, setProjects] = useState<Project[]>()
  const [jobs, setJobs] = useState<Job[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    const fail = (e: Error) => setError(e.message)
    api.projects().then(setProjects, fail)
    api.jobs().then(setJobs, fail)
  }, [projectId])

  return (
    <main className="mx-auto max-w-3xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">Models</h1>
        <ProjectFilter path="#/models" projects={projects ?? []} chosen={projectId} />
      </div>
      {error && <p className="rounded bg-red-100 p-2 text-red-800 dark:bg-red-950 dark:text-red-200">{error}</p>}
      {projectId ? (
        <ProjectModel key={projectId} projectId={projectId} />
      ) : (
        <ul className="space-y-2">
          {projects?.length === 0 && <li className={muted}>No projects yet.</li>}
          {projects?.map((p) => {
            // The class furthest from having enough boxes to train on.
            const fewest = [...p.classes].sort(
              (a, b) => (p.class_boxes[a] ?? 0) - (p.class_boxes[b] ?? 0),
            )[0]
            const champion = championOf(jobs, p.id)
            return (
              <li key={p.id} className="space-y-1 rounded bg-white px-3 py-2 dark:bg-stone-800">
                <div className="flex flex-wrap items-center gap-3">
                  <a className="font-medium underline" href={withProject('#/models', p.id)}>
                    {p.name}
                  </a>
                  <span className={muted}>
                    {p.done} of {p.images} labelled
                  </span>
                  <span className="ml-auto">
                    {champion ? `Champion: version ${champion}` : 'No champion yet'}
                  </span>
                </div>
                {fewest !== undefined && (
                  <div className="grid grid-cols-[14rem_1fr] items-center gap-3 text-sm">
                    <span className={muted}>
                      Fewest boxes: {fewest}, {p.class_boxes[fewest] ?? 0}
                    </span>
                    <Progress boxes={p.class_boxes[fewest] ?? 0} className="h-2" />
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </main>
  )
}
