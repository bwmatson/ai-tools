import { useEffect, useState } from 'react'
import { api, type Job, type Project } from '../api.ts'
import type { Settings, Trial } from '../hyperparameters.ts'
import { active } from '../jobs.ts'
import { Explained, Fixed, Trials } from './Hyperparameters.tsx'
import type { Evaluated } from '../evaluation.ts'
import { Evaluation } from './Evaluation.tsx'
import { withFilters, withProject } from '../route.ts'
import { ProjectFilter } from './ProjectFilter.tsx'
import { JobRow, waitingUntil } from './JobRow.tsx'
import { StopButton } from './StopButton.tsx'
import { JobProgress } from './JobProgress.tsx'
import { muted } from '../styles.ts'

const heading = 'text-lg font-semibold'
const KINDS = ['suggest', 'train', 'tune', 'promote', 'prioritise', 'similar']

// Asks again every few seconds.
function usePolled<T>(load: () => Promise<T>, key: string) {
  const [value, setValue] = useState<T>()
  const [error, setError] = useState('')
  useEffect(() => {
    const refresh = () =>
      load().then(
        (found) => {
          setValue(found)
          setError('')
        },
        (e: Error) => setError(e.message),
      )
    void refresh()
    const timer = window.setInterval(refresh, 2000)
    return () => clearInterval(timer)
    // `load` is remade on every render; `key` says when it asks for something else.
  }, [key])
  return { value, error }
}

const Failure = ({ message }: { message: string }) => (
  <p className="rounded bg-red-100 p-2 text-red-800 dark:bg-red-950 dark:text-red-200">{message}</p>
)

function useProjects() {
  const [projects, setProjects] = useState<Project[]>([])
  useEffect(() => {
    api.projects().then(setProjects, () => {})
  }, [])
  return { projects, names: new Map(projects.map((p) => [p.id, p.name])) }
}

// Every job, those still to finish first.
export function Jobs({ projectId, kind }: { projectId: number | undefined; kind?: string }) {
  const { value: all, error } = usePolled(api.jobs, 'jobs')
  const { projects, names } = useProjects()
  const jobs = all?.filter(
    (j) => (!projectId || j.params.project_id === projectId) && (!kind || j.kind === kind),
  )
  const list = (title: string, found: Job[], empty: string) => (
    <section className="space-y-2">
      <h2 className={heading}>{title}</h2>
      {found.length === 0 && <p className={muted}>{empty}</p>}
      <ul className="space-y-1">
        {found.map((job) => (
          <JobRow key={job.id} job={job} project={names.get(job.params.project_id ?? -1)} />
        ))}
      </ul>
    </section>
  )
  return (
    <main className="mx-auto max-w-3xl space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">Jobs</h1>
        <div className="flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2">
            Type
            <select
              className="rounded border border-stone-300 bg-white px-2 py-1 dark:border-stone-600 dark:bg-stone-800"
              value={kind ?? ''}
              onChange={(e) =>
                (location.hash = withFilters('#/jobs', {
                  project: projectId,
                  kind: e.target.value || undefined,
                }))
              }
            >
              <option value="">All types</option>
              {KINDS.map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          </label>
          <ProjectFilter path="#/jobs" projects={projects} chosen={projectId} kind={kind} />
        </div>
      </div>
      {error && <Failure message={error} />}
      {jobs && list('Active', jobs.filter(active), 'Nothing running or waiting.')}
      {jobs && list('Finished', jobs.filter((j) => !active(j)), 'None yet.')}
    </main>
  )
}

const shown = (value: unknown) =>
  typeof value === 'object' ? JSON.stringify(value) : String(value)

function Values({ title, values }: { title: string; values: Record<string, unknown> }) {
  return (
    <section className="space-y-1">
      <h2 className={heading}>{title}</h2>
      <dl className="grid grid-cols-[12rem_1fr] gap-x-3 text-sm">
        {Object.entries(values).map(([name, value]) => (
          <div key={name} className="contents">
            <dt className={muted}>{name}</dt>
            <dd className="break-all">{shown(value)}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

// One job: how far it is, and everything it has said.
export function JobDetail({ jobId }: { jobId: number }) {
  const { value: job, error } = usePolled(() => api.job(jobId), `job-${jobId}`)
  const { names } = useProjects()
  return (
    <main className="mx-auto max-w-5xl space-y-6 p-6">
      <p>
        <a className="underline" href="#/">
          Projects
        </a>{' '}
        /{' '}
        <a className="underline" href="#/jobs">
          Jobs
        </a>{' '}
        / <strong>#{jobId}</strong>
      </p>
      {error && <Failure message={error} />}
      {job && <Report job={job} names={names} />}
    </main>
  )
}

// What a job's result and settings hold, apart from what is shown as tables of their own.
function partsOf(job: Job) {
  const { trials, settings, trial, evaluation, ...result } = (job.result ?? {}) as {
    trial?: unknown
    evaluation?: Evaluated
    trials?: Trial[]
    settings?: Settings
  } & Record<string, unknown>
  const used = settings ?? (job.params.settings as Settings | undefined)
  const { settings: _, ...params } = job.params as Record<string, unknown>
  return { trials, trial, evaluation, result, used, params }
}

function Report({ job, names }: { job: Job; names: Map<number, string> }) {
  const parts = partsOf(job)
  return (
    <>
      <Standing job={job} names={names} />
      <Results job={job} {...parts} />
      <History history={job.history} />
      <Values title="Settings" values={parts.params} />
      {job.kind === 'tune' && (
        <p className={`text-sm ${muted}`}>
          <strong>steps</strong> is the number of trials, <strong>backend</strong> the model
          that picks each trial's settings, and <strong>timeout_minutes</strong> the longest
          one trial may run.
        </p>
      )}
      {(job.kind === 'train' || job.kind === 'tune') && (
        <Trained tuning={job.kind === 'tune'} used={parts.used} />
      )}
    </>
  )
}

// Where it stands, and a way to stop it.
function Standing({ job, names }: { job: Job; names: Map<number, string> }) {
  const projectId = job.params.project_id
  const waiting = waitingUntil(job)
  return (
    <section className="space-y-2">
      <h2 className={heading}>
        {job.kind}: {job.status}
      </h2>
      <StopButton job={job} />
      {projectId != null && (
        <p>
          <a className="underline" href={withProject('#/models', projectId as number)}>
            {names.get(projectId) ?? `project ${projectId}`}
          </a>{' '}
          <span className={muted}>queued {new Date(job.created_at).toLocaleString()}</span>
        </p>
      )}
      <p className={job.status === 'failed' ? 'text-red-700 dark:text-red-400' : ''}>
        {job.message}
        {waiting && ` (${waiting})`}
      </p>
      <JobProgress job={job} className="h-3" />
    </section>
  )
}

function Results({ job, trials, trial, evaluation, result }: { job: Job } & ReturnType<typeof partsOf>) {
  const projectId = job.params.project_id
  return (
    <>
      {job.result && <Values title="Result" values={result} />}
      {evaluation?.new && <Evaluation evaluation={evaluation} version={String(result.version)} />}
      {!!trial && projectId != null && (
        <p>
          A trial: its boxes are on the{' '}
          <a className="underline" href={withProject('#/models', projectId as number)}>
            Models page
          </a>
          , not on the photos.
        </p>
      )}
      {trials && (
        <section className="space-y-1">
          <h2 className={heading}>Trials</h2>
          <p className={`text-sm ${muted}`}>
            The score is mAP50-95 on the validation photos, from 0 to 1, higher better: how many
            objects are found with the right class and how closely their boxes fit. The best
            trial's settings were then used for the final training.
          </p>
          <Trials trials={trials} />
        </section>
      )}
    </>
  )
}

// Everything it has said, the latest first.
function History({ history }: { history: Job['history'] }) {
  return (
    <section className="space-y-1">
      <h2 className={heading}>Progress so far</h2>
      {history.length === 0 && <p className={muted}>Nothing yet.</p>}
      <ol className="text-sm">
        {[...history].reverse().map((event, i) => (
          <li key={history.length - i} className="flex gap-3">
            <span className={muted}>{new Date(event.at).toLocaleTimeString()}</span>
            <span className="grow">{event.message}</span>
            {event.progress != null && <span>{Math.round(event.progress * 100)}%</span>}
          </li>
        ))}
      </ol>
    </section>
  )
}

// The hyperparameters a training or tuning run uses.
function Trained({ tuning, used }: { tuning: boolean; used: Settings | undefined }) {
  return (
    <section className="space-y-1">
      <h2 className={heading}>Hyperparameters</h2>
      {tuning && !used && (
        <p className={`text-sm ${muted}`}>
          These are what the tuning changes. Each trial's values and score appear under
          Progress so far as it ends.
        </p>
      )}
      <Explained used={used} />
      <p className={`pt-3 text-sm ${muted}`}>Every run also uses these, which can't be changed here.</p>
      <Fixed />
    </section>
  )
}
