import { useEffect, useState } from 'react'
import { api, type Job } from '../api.ts'
import { ClassInput } from './ClassInput.tsx'

const button = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-3 py-1 hover:bg-stone-50 dark:hover:bg-stone-700 disabled:opacity-40'

const toggle = (list: string[], item: string) =>
  list.includes(item) ? list.filter((i) => i !== item) : [...list, item]

function Grid({ paths, chosen, pick }: { paths: string[]; chosen: string[]; pick: (p: string) => void }) {
  return (
    <div className="flex max-h-96 flex-wrap gap-2 overflow-auto">
      {paths.map((path) => (
        <button
          key={path}
          title={path}
          aria-pressed={chosen.includes(path)}
          className={`rounded border-4 ${chosen.includes(path) ? 'border-stone-800 dark:border-stone-100' : 'border-transparent'}`}
          onClick={() => pick(path)}
        >
          <img src={api.thumbnail(path)} alt={path} loading="lazy" className="h-28 w-28 object-cover" />
        </button>
      ))}
    </div>
  )
}

// Pick a few examples, have the worker rank the folder by likeness, keep what fits.
export function Similar({ folder, onChosen }: { folder: string; onChosen: (paths: string[]) => void }) {
  const [filter, setFilter] = useState('')
  const [images, setImages] = useState<string[]>([])
  const [known, setKnown] = useState<[string, number][]>([])
  const [none, setNone] = useState('')
  const [examples, setExamples] = useState<string[]>([])
  const [job, setJob] = useState<Job>()
  const [found, setFound] = useState<string[]>([])
  const [chosen, setChosen] = useState<string[]>([])
  const [error, setError] = useState('')
  const fail = (e: Error) => setError(e.message)

  const show = () => {
    const labels = filter.split(',').map((l) => l.trim()).filter(Boolean)
    setError('')
    setNone('')
    api.folderImages(folder, labels).then((paths) => {
      setImages(paths)
      if (!paths.length) setNone(labels.join(' or '))
    }, fail)
  }

  useEffect(() => {
    if (folder) api.folderClasses(folder).then(setKnown, fail)
  }, [folder])

  useEffect(() => {
    if (!job || job.status === 'done' || job.status === 'failed') return
    const timer = window.setTimeout(() => api.job(job.id).then(setJob, fail), 2000)
    return () => clearTimeout(timer)
  }, [job])

  useEffect(() => {
    if (job?.status !== 'done') return
    const ranked = (job.result?.images ?? []) as { path: string }[]
    const paths = ranked.map((r) => r.path)
    setFound(paths)
    setChosen([...examples, ...paths])
    // Only when the job finishes: later picks of examples are for the next search.
  }, [job?.status])

  useEffect(() => onChosen(chosen), [chosen, onChosen])

  if (!folder) return <p className="text-stone-500 dark:text-stone-400">Choose a folder first.</p>
  return (
    <div className="space-y-2">
      {error && <p className="text-red-700 dark:text-red-400">{error}</p>}
      <div className="flex gap-2">
        <ClassInput
          value={filter}
          known={known}
          placeholder="Only offer photos with… (optional class or label)"
          onChange={setFilter}
          onEnter={show}
        />
        <button className={button} onClick={show}>
          Show examples to pick from
        </button>
      </div>
      {none && (
        <p role="status" className="text-stone-500 dark:text-stone-400">
          No photos here have {none}. A class is found once a box of it has been drawn or accepted.
        </p>
      )}
      {images.length > 0 && <Grid paths={images} chosen={examples} pick={(p) => setExamples(toggle(examples, p))} />}
      <button
        className={button}
        disabled={examples.length === 0 || job?.status === 'queued' || job?.status === 'running'}
        onClick={() => api.addJob('similar', { folder, examples }).then(setJob, fail)}
      >
        Search the folder for images like these ({examples.length})
      </button>
      {job && job.status !== 'done' && (
        <p role="status">
          {job.status}: {job.message || 'waiting for the worker'}
        </p>
      )}
      {found.length > 0 && (
        <>
          <p>
            {chosen.length} images chosen (the examples and the closest matches, best first). Click
            to leave one out.
          </p>
          <Grid paths={found} chosen={chosen} pick={(p) => setChosen(toggle(chosen, p))} />
        </>
      )}
    </div>
  )
}
