import { useEffect, useMemo, useState } from 'react'
import { api, type Job } from '../api.ts'
import { ClassInput } from './ClassInput.tsx'
import { StopButton } from './StopButton.tsx'
import { active } from '../jobs.ts'
import { kept, percent, SORTS, sorted, threshold, type Combine, type Match, type Sort } from '../results.ts'
import { button, muted } from '../styles.ts'

const toggle = (list: string[], item: string) =>
  list.includes(item) ? list.filter((i) => i !== item) : [...list, item]

const field = 'rounded border border-stone-300 bg-white px-2 py-1 dark:border-stone-600 dark:bg-stone-800'
function Grid({
  paths,
  chosen,
  pick,
  note,
}: {
  paths: string[]
  chosen: (p: string) => boolean
  pick: (p: string) => void
  note?: (p: string) => string | undefined
}) {
  return (
    <div className="flex max-h-96 flex-wrap gap-2 overflow-auto">
      {paths.map((path) => (
        <button
          key={path}
          title={path}
          aria-pressed={chosen(path)}
          className={`relative rounded border-4 ${chosen(path) ? 'border-stone-800 dark:border-stone-100' : 'border-transparent'}`}
          onClick={() => pick(path)}
        >
          <img src={api.thumbnail(path)} alt={path} loading="lazy" className="h-28 w-28 object-cover" />
          {note?.(path) && (
            <span className="absolute bottom-0 right-0 rounded-tl bg-black/70 px-1 text-xs text-white">
              {note(path)}
            </span>
          )}
        </button>
      ))}
    </div>
  )
}

function useFolderClasses(folder: string, fail: (e: Error) => void) {
  const [known, setKnown] = useState<[string, number][]>([])
  useEffect(() => {
    if (folder) api.folderClasses(folder).then(setKnown, fail)
  }, [folder])
  return known
}

// Asks again after a moment, while the job has still to finish.
function useFollowed(job: Job | undefined, setJob: (job: Job) => void, fail: (e: Error) => void) {
  useEffect(() => {
    if (!job || !active(job)) return
    const timer = window.setTimeout(() => api.job(job.id).then(setJob, fail), 2000)
    return () => clearTimeout(timer)
  }, [job])
}

// What a finished search found, and what of it is chosen.
function useMatches(
  job: Job | undefined,
  { most, position, combine, left }: { most: number; position: number; combine: Combine; left: string[] },
) {
  const result = job?.status === 'done' ? job.result : undefined
  const used = useMemo(() => (result?.examples ?? []) as string[], [result])
  const found = useMemo(() => (result?.images ?? []) as Match[], [result])
  const scored = found.some((m) => m.probability !== undefined)
  const atLeast = scored ? threshold(position) : 0
  const two = found.some((m) => m.by_words !== undefined)
  const matches = useMemo(
    () => kept(found, used, most, atLeast, combine),
    [found, used, most, atLeast, combine],
  )
  const chosen = useMemo(
    () => [...used, ...matches.map((m) => m.path)].filter((p) => !left.includes(p)),
    [used, matches, left],
  )
  const searched = String(job?.params.text ?? '')
  return { result, used, found, scored, atLeast, two, matches, chosen, searched }
}

// Search a folder by words, by example photos, or both, and keep what fits.
// Both rankings are asked for, so either/both can be changed without searching.
export function Similar({ folder, onChosen }: { folder: string; onChosen: (paths: string[], words: string) => void }) {
  const [combine, setCombine] = useState<Combine>('either')
  const [words, setWords] = useState('')
  const [most, setMost] = useState(60)
  const [filter, setFilter] = useState('')
  const [images, setImages] = useState<string[]>([])
  const [none, setNone] = useState('')
  const [examples, setExamples] = useState<string[]>([])
  const [job, setJob] = useState<Job>()
  const [left, setLeft] = useState<string[]>([])
  // The one grid shows either photos to take examples from, or what was found.
  const [picking, setPicking] = useState(false)
  const [sort, setSort] = useState<Sort>('best match')
  const [position, setPosition] = useState(0)
  const [error, setError] = useState('')
  const fail = (e: Error) => setError(e.message)

  const named = () => filter.split(',').map((l) => l.trim()).filter(Boolean)
  const searching = !!job && active(job)
  const ready = words.trim() !== '' || examples.length > 0

  const show = () => {
    const labels = named()
    setError('')
    setNone('')
    setPicking(true)
    api.folderImages(folder, labels).then((paths) => {
      setImages(paths)
      if (!paths.length) setNone(labels.join(' or '))
    }, fail)
  }

  const search = () => {
    if (!ready || searching) return
    setError('')
    setLeft([])
    setPicking(false)
    // Or the last search's results show until the new job is accepted.
    setJob(undefined)
    // The ranking is asked for in full, so that "Best" and the slider can be
    // changed afterwards without searching again.
    api
      .addJob('similar', {
        folder,
        limit: 2000,
        text: words.trim(),
        examples,
        classes: named(),
      })
      .then(setJob, fail)
  }

  const known = useFolderClasses(folder, fail)
  useFollowed(job, setJob, fail)

  const { result, used, found, scored, atLeast, two, matches, chosen, searched } = useMatches(job, {
    most,
    position,
    combine,
    left,
  })
  useEffect(() => onChosen(chosen, searched), [chosen, searched, onChosen])

  if (!folder) return <p className={muted}>Choose a folder first.</p>
  return (
    <div className="space-y-2">
      {error && <p className="text-red-700 dark:text-red-400">{error}</p>}
      <p className="font-medium">Label or description</p>
      <div className="flex">
        <ClassInput
          label="Label or description"
          value={words}
          known={known}
          placeholder="starfish, a shark near the bottom…"
          onChange={setWords}
          onEnter={search}
        />
      </div>
      <p className="font-medium">Example photos</p>
      <div className="flex gap-2">
        <ClassInput
          label="Classes of examples"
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
      <Examples none={none} count={examples.length} onClear={() => setExamples([])} />
      <Searching
        most={most}
        onMost={setMost}
        ready={ready}
        searching={searching}
        onSearch={search}
        job={job}
        onStopped={setJob}
      />
      {picking && images.length > 0 && (
        <>
          <p>Click the photos to use as examples ({examples.length} picked), then Search.</p>
          <Grid
            paths={images}
            chosen={(p) => examples.includes(p)}
            pick={(p) => setExamples(toggle(examples, p))}
          />
        </>
      )}
      {result && !picking && (
        <>
          <p>
            {chosen.length} images chosen
            {used.length > 0 && `, ${used.filter((p) => !left.includes(p)).length} of them your examples`}.
            Click a photo to leave it out.
          </p>
          <Narrowing
            two={two}
            scored={scored}
            combine={combine}
            onCombine={setCombine}
            sort={sort}
            onSort={setSort}
            position={position}
            onPosition={setPosition}
            atLeast={atLeast}
          />
          <Found
            found={found}
            used={used}
            matches={matches}
            sort={sort}
            left={left}
            onToggle={(p) => setLeft(toggle(left, p))}
          />
        </>
      )}
    </div>
  )
}

// What came of asking for examples.
function Examples({ none, count, onClear }: { none: string; count: number; onClear: () => void }) {
  return (
    <>
      {none && (
        <p role="status" className={muted}>
          No photos here have {none}. A class is found once a box of it has been drawn or accepted.
        </p>
      )}
      {count > 0 && (
        <p>
          {count} examples picked.{' '}
          <button className="underline" onClick={onClear}>
            Clear them
          </button>
        </p>
      )}
    </>
  )
}

// How many to keep, the search itself and how it is doing.
function Searching({
  most,
  onMost,
  ready,
  searching,
  onSearch,
  job,
  onStopped,
}: {
  most: number
  onMost: (most: number) => void
  ready: boolean
  searching: boolean
  onSearch: () => void
  job: Job | undefined
  onStopped: (job: Job) => void
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <label className="flex items-center gap-1">
        Best
        <input
          type="number"
          min={1}
          max={2000}
          className={`w-20 ${field}`}
          value={most}
          onChange={(e) => onMost(Number(e.target.value) || 1)}
        />
      </label>
      <button className={button} disabled={!ready || searching} onClick={onSearch}>
        Search
      </button>
      <Progressing job={job} onStopped={onStopped} />
    </div>
  )
}

// How the search job is doing, and a way to stop it.
function Progressing({ job, onStopped }: { job: Job | undefined; onStopped: (job: Job) => void }) {
  if (!job) return null
  return (
    <>
      {job.status !== 'done' && (
        <span role="status" className={muted}>
          {job.status}: {job.message || 'waiting for the worker'}
        </span>
      )}
      <StopButton key={job.id} job={job} onStopped={onStopped} />
    </>
  )
}

// How the results are matched, ordered and cut off.
function Narrowing({
  two,
  scored,
  combine,
  onCombine,
  sort,
  onSort,
  position,
  onPosition,
  atLeast,
}: {
  two: boolean
  scored: boolean
  combine: Combine
  onCombine: (combine: Combine) => void
  sort: Sort
  onSort: (sort: Sort) => void
  position: number
  onPosition: (position: number) => void
  atLeast: number
}) {
  return (
    <div className="flex flex-wrap items-center gap-4">
      {two && (
        <label>
          Match{' '}
          <select className={field} value={combine} onChange={(e) => onCombine(e.target.value as Combine)}>
            <option value="either">either the words or the examples</option>
            <option value="both">both the words and the examples</option>
          </select>
        </label>
      )}
      <label>
        Sort by{' '}
        <select className={field} value={sort} onChange={(e) => onSort(e.target.value as Sort)}>
          {SORTS.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </label>
      {scored && (
        <label className="flex items-center gap-2">
          Drop matches under
          <input
            type="range"
            min={0}
            max={100}
            value={position}
            onChange={(e) => onPosition(Number(e.target.value))}
          />
          <span className="w-16">{atLeast ? percent(atLeast) : 'off'}</span>
        </label>
      )}
    </div>
  )
}

// The examples and the matches; a click leaves one out.
function Found({
  found,
  used,
  matches,
  sort,
  left,
  onToggle,
}: {
  found: Match[]
  used: string[]
  matches: Match[]
  sort: Sort
  left: string[]
  onToggle: (path: string) => void
}) {
  const probability = new Map(found.map((m) => [m.path, m.probability]))
  return (
    <>
      {matches.length === 0 && <p className={muted}>No match is over the threshold.</p>}
      <Grid
        paths={[...used, ...sorted(matches, sort).map((m) => m.path)]}
        chosen={(p) => !left.includes(p)}
        pick={onToggle}
        note={(p) => {
          if (used.includes(p)) return 'example'
          const odds = probability.get(p)
          return odds === undefined ? undefined : percent(odds)
        }}
      />
    </>
  )
}
