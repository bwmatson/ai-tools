import { useEffect, useState } from 'react'
import { api, type Job, type JobKind, type Project, type Saved, type SaveTo } from '../api.ts'
import { active, useJobs } from '../jobs.ts'
import { GOOD, MINIMUM, readiness } from '../readiness.ts'
import { withProject } from '../route.ts'
import { Progress } from './Progress.tsx'
import { Explained, Fixed } from './Hyperparameters.tsx'
import { JobRow } from './JobRow.tsx'
import { SaveToBoxes } from './SaveTo.tsx'
import { Synced } from './Synced.tsx'
import { Suggest } from './Suggest.tsx'

const button = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-3 py-1 hover:bg-stone-50 dark:hover:bg-stone-700 disabled:opacity-40'
const input = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-2 py-1'

const summary = (job: Job) => {
  const result = job.result ?? {}
  if (Array.isArray(result.trial)) return `trial: ${result.model}`
  const shown = ['model', 'images', 'boxes', 'left', 'findings', 'ordered', 'version', 'champion', 'dataset', 'valid_map50_95', 'test_map50_95']
  return shown
    .filter((key) => ['string', 'number'].includes(typeof result[key]))
    .map((key) => `${key}: ${typeof result[key] === 'number' ? Number((result[key] as number).toFixed(3)) : result[key]}`)
    .join(' · ')
}

function ProjectJobs({
  projectId,
  jobs,
  worker,
  onPromote,
}: {
  projectId: number
  jobs: Job[]
  worker: boolean
  onPromote: (version: unknown) => void
}) {
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold">
        Jobs{' '}
        <a className="text-sm font-normal underline" href={withProject('#/jobs', projectId)}>
          all jobs
        </a>
      </h2>
      {!worker && (
        <p role="alert" className="rounded bg-amber-100 p-2 dark:bg-amber-950">
          Nothing is watching for jobs, so queued ones wait. Set up the timer on this
          machine: <code>scripts/object-detector-ml.sh install-timer</code>
        </p>
      )}
      {jobs.length === 0 && <p className="text-stone-500 dark:text-stone-400">None yet.</p>}
      <ul className="max-h-64 space-y-1 overflow-auto">
        {jobs.map((job) => (
          <JobRow key={job.id} job={job}>
            <span className="text-sm">{summary(job)}</span>
            {typeof job.result?.version === 'string' && (
              <button
                className={`${button} ml-auto`}
                onClick={() => onPromote(job.result?.version)}
              >
                Make champion
              </button>
            )}
          </JobRow>
        ))}
      </ul>
    </section>
  )
}

// How far each class is from having enough boxes to train on.
function LabelledBoxes({ project }: { project: Project | undefined }) {
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold">Labelled boxes</h2>
      <p className="text-stone-500 dark:text-stone-400">
        Aim for at least {MINIMUM} boxes of each class (the mark), {GOOD} for good results. A
        guide, not a limit. Only boxes on labelled photos count.
      </p>
      <ul className="space-y-2">
        {project?.classes.map((name) => {
          const count = project.class_boxes[name] ?? 0
          return (
            <li key={name} className="grid grid-cols-[6rem_1fr_19rem] items-center gap-3">
              <span className="truncate">{name}</span>
              <Progress boxes={count} className="h-3" />
              <span className="text-sm">
                {count} · {readiness(count).text}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

// Suggest boxes, train, tune and pick the champion; the worker on this machine does the work.
export function ProjectModel({ projectId }: { projectId: number }) {
  const [project, setProject] = useState<Project>()
  const { jobs, worker, refresh } = useJobs(projectId)
  const [error, setError] = useState('')
  const [epochs, setEpochs] = useState(30)
  const [variant, setVariant] = useState('medium')
  const [backend, setBackend] = useState('claude')
  const [steps, setSteps] = useState(4)

  // Counts change when a job ends.
  const finished = jobs.filter((j) => !active(j)).length
  useEffect(() => {
    api.project(projectId).then(setProject, (e: Error) => setError(e.message))
  }, [projectId, finished])

  const [saved, setSaved] = useState<Saved>()
  const [saving, setSaving] = useState(false)
  const change = (asked: Promise<Saved>) => {
    setError('')
    setSaved(undefined)
    setSaving(true)
    asked
      .then((found) => {
        setProject(found.project)
        setSaved(found)
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setSaving(false))
  }
  const saveTo = (to: SaveTo) => change(api.saveTo(projectId, to))
  const add = (kind: JobKind, params: object) => {
    setError('')
    return api.addJob(kind, { project_id: projectId, ...params }).then(refresh)
  }
  const start = (kind: JobKind, params: object) =>
    void add(kind, params).catch((e: Error) => setError(e.message))

  return (
    <div className="space-y-6">
      <p>
        <a className="underline" href={`#/project/${projectId}/0`}>
          Label {project?.name}
        </a>
        <span className="text-stone-500 dark:text-stone-400">
          {' '}
          {project?.done} of {project?.images} labelled
        </span>
      </p>
      {error && <p className="rounded bg-red-100 dark:bg-red-950 p-2 text-red-800 dark:text-red-200">{error}</p>}

      <ProjectJobs projectId={projectId} jobs={jobs} worker={worker} onPromote={(version) => start('promote', { version })} />

      <LabelledBoxes project={project} />

      {project && (
        <section className="space-y-2">
          <h2 className="text-lg font-semibold">Where boxes are saved</h2>
          <p className="text-stone-500 dark:text-stone-400">
            Files are written with the photos, for other tools. Ticking one also writes what is
            labelled already; unticking leaves its files. Turning the database on reads the files
            into it. To train YOLO elsewhere, use the export on the Projects page.
          </p>
          <SaveToBoxes
            value={project.saving.to}
            place={project.saving.place}
            disabled={saving}
            onChange={saveTo}
          />
          {saving && <p role="status">Reading the files…</p>}
          <Synced project={project} saved={saved} onAgain={() => change(api.sync(projectId))} />
        </section>
      )}

      {project && (
        <Suggest
          key={project.id}
          project={project}
          jobs={jobs}
          onProject={setProject}
          start={(params) => add('suggest', params)}
          onError={setError}
        />
      )}

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">What to label next</h2>
        <p className="text-stone-500 dark:text-stone-400">
          Puts the unlabelled photos that would teach the model most first: those the champion is least
          sure of, and least like the ones already labelled. <strong>Next unlabelled</strong> and
          Suggest boxes then follow that order; near copies come last. Run it again after labelling
          a batch or training.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button
            className={button}
            disabled={jobs.some((j) => j.kind === 'prioritise' && active(j))}
            onClick={() => start('prioritise', {})}
          >
            Choose what to label next
          </button>
          {!!project?.prioritised && (
            <>
              <span className="text-stone-500 dark:text-stone-400">
                {project.prioritised} photos in order
              </span>
              <button
                className={button}
                onClick={() => void api.folderOrder(projectId).then(setProject, (e: Error) => setError(e.message))}
              >
                Back to folder order
              </button>
            </>
          )}
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Train</h2>
        <p className="text-stone-500 dark:text-stone-400">
          Stops the local LLM for the run if the GPU is needed, and only after 5 quiet minutes.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <label>
            Size{' '}
            <select className={`${input} w-28`} value={variant} onChange={(e) => setVariant(e.target.value)}>
              <option>nano</option>
              <option>small</option>
              <option>medium</option>
            </select>
          </label>
          <label>
            Epochs{' '}
            <input className={`${input} w-24`} type="number" min={1} max={300} value={epochs} onChange={(e) => setEpochs(Number(e.target.value))} />
          </label>
          <button className={button} onClick={() => start('train', { settings: { variant, epochs } })}>
            Train
          </button>
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Tune with AIDE</h2>
        <p className="text-stone-500 dark:text-stone-400">
          A model tries training settings, then the best ones are trained and registered.
        </p>
        <details>
          <summary className="cursor-pointer underline">What it can change</summary>
          <Explained />
        </details>
        <details>
          <summary className="cursor-pointer underline">What stays fixed, training or tuning</summary>
          <Fixed />
        </details>
        <div className="flex flex-wrap items-center gap-2">
          <label>
            Ask{' '}
            <select className={`${input} w-28`} value={backend} onChange={(e) => setBackend(e.target.value)}>
              <option value="claude">claude -p</option>
              <option value="local">local LLM</option>
              <option value="modal">Modal</option>
            </select>
          </label>
          <label>
            Trials{' '}
            <input className={`${input} w-24`} type="number" min={1} max={30} value={steps} onChange={(e) => setSteps(Number(e.target.value))} />
          </label>
          <button className={button} onClick={() => start('tune', { backend, steps })}>
            Tune
          </button>
        </div>
      </section>

    </div>
  )
}
