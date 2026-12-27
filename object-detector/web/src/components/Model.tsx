import { useCallback, useEffect, useState } from 'react'
import { api, type Job, type JobKind, type Project } from '../api.ts'

const button = 'rounded border border-stone-300 bg-white px-3 py-1 hover:bg-stone-50 disabled:opacity-40'
const input = 'rounded border border-stone-300 bg-white px-2 py-1'

const summary = (job: Job) => {
  const result = job.result ?? {}
  const shown = ['model', 'images', 'boxes', 'version', 'champion', 'dataset', 'valid_map50_95', 'test_map50_95']
  return shown
    .filter((key) => ['string', 'number'].includes(typeof result[key]))
    .map((key) => `${key}: ${typeof result[key] === 'number' ? Number((result[key] as number).toFixed(3)) : result[key]}`)
    .join(' · ')
}

// Suggest boxes, train, tune and pick the champion; the worker on this machine does the work.
export function Model({ projectId }: { projectId: number }) {
  const [project, setProject] = useState<Project>()
  const [jobs, setJobs] = useState<Job[]>([])
  const [error, setError] = useState('')
  const [epochs, setEpochs] = useState(30)
  const [variant, setVariant] = useState('medium')
  const [backend, setBackend] = useState('claude')
  const [steps, setSteps] = useState(4)

  const refresh = useCallback(
    () =>
      api.jobs().then(
        (all) => setJobs(all.filter((j) => j.params.project_id === projectId)),
        (e: Error) => setError(e.message),
      ),
    [projectId],
  )

  useEffect(() => {
    api.project(projectId).then(setProject, (e: Error) => setError(e.message))
    void refresh()
    const timer = window.setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [projectId, refresh])

  const start = (kind: JobKind, params: object) => {
    setError('')
    api.addJob(kind, { project_id: projectId, ...params }).then(refresh, (e: Error) => setError(e.message))
  }

  return (
    <main className="mx-auto max-w-3xl space-y-6 p-6">
      <p>
        <a className="underline" href="#/">
          Projects
        </a>{' '}
        / <strong>{project?.name}</strong>{' '}
        <a className="underline" href={`#/project/${projectId}/0`}>
          label
        </a>
        <span className="text-stone-500">
          {' '}
          {project?.done} of {project?.images} labelled
        </span>
      </p>
      {error && <p className="rounded bg-red-100 p-2 text-red-800">{error}</p>}

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Suggest boxes</h2>
        <p className="text-stone-500">
          On unlabelled photos, with the champion model, or before there is one by looking for things
          like your boxes.
        </p>
        <button className={button} onClick={() => start('suggest', {})}>
          Suggest boxes
        </button>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Train</h2>
        <p className="text-stone-500">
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
        <p className="text-stone-500">
          A model tries training settings, then the best ones are trained and registered.
        </p>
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

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Jobs</h2>
        {jobs.length === 0 && <p className="text-stone-500">None yet.</p>}
        <ul className="space-y-1">
          {jobs.map((job) => (
            <li key={job.id} className="flex flex-wrap items-center gap-2 rounded bg-white px-2 py-1">
              <span className="font-medium">
                #{job.id} {job.kind}
              </span>
              <span className={job.status === 'failed' ? 'text-red-700' : 'text-stone-500'}>
                {job.status}
                {job.status !== 'done' && job.message && `: ${job.message}`}
              </span>
              <span className="text-sm">{summary(job)}</span>
              {typeof job.result?.version === 'string' && (
                <button className={`${button} ml-auto`} onClick={() => start('promote', { version: job.result?.version })}>
                  Make champion
                </button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </main>
  )
}
