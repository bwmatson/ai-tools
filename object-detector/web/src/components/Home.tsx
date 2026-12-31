import { useEffect, useState } from 'react'
import { api, RequestError, type CategoryUse, type LabelSummary, type Listing, type Place, type Project } from '../api.ts'
import { Categories } from './Categories.tsx'
import { LabelPicker } from './LabelPicker.tsx'
import { boxable, nameOf } from '../labels.ts'
import { SaveToBoxes, somewhere } from './SaveTo.tsx'
import { button, input, primary } from '../styles.ts'

export function Home() {
  const [projects, setProjects] = useState<Project[]>([])
  const [listing, setListing] = useState<Listing>()
  const [path, setPath] = useState('')
  const [summary, setSummary] = useState<LabelSummary>()
  const [sources, setSources] = useState<string[]>([])
  const [reading, setReading] = useState(false)
  const [name, setName] = useState('')
  const [classes, setClasses] = useState('')
  const [chosenUses, setChosenUses] = useState<Record<string, CategoryUse>>({})
  const [saveTo, setSaveTo] = useState({ db: false, coco: true, yolo: true })
  const [place, setPlace] = useState<Place>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<RequestError | Error>()

  const refresh = () => api.projects().then(setProjects, setError)

  useEffect(() => {
    void refresh()
  }, [])

  useEffect(() => {
    setSummary(undefined)
    setSources([])
    setChosenUses({})
    setReading(false)
    setError(undefined)
    setPlace(undefined)
    api.folders(path).then(setListing, setError)
  }, [path])

  useEffect(() => {
    if (!reading) return
    let current = true
    api.labels(path, sources).then(
      (found) => current && setSummary(found),
      (e: Error) => current && setError(e),
    )
    return () => {
      current = false
    }
  }, [path, sources, reading])

  const classList = classes.split(',').map((c) => c.trim()).filter(Boolean)

  // It reads the whole folder, so not while still looking for the right one.
  const chosen = !!path && (reading || classList.length > 0)
  useEffect(() => {
    if (!chosen) return
    let current = true
    api.place(path).then(
      (found) => current && setPlace(found),
      (e: Error) => current && setError(e),
    )
    return () => {
      current = false
    }
  }, [path, chosen])

  async function create() {
    setBusy(true)
    setError(undefined)
    try {
      const made = await api.create({ name: name.trim() || path, folder: path, classes: classList, save_to: saveTo, categories: chosenUses })
      location.hash = `#/project/${made.id}/0`
    } catch (e) {
      setError(e as Error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto max-w-3xl space-y-8 p-6">
      {error && <Failure error={error} />}

      <Projects projects={projects} onRemove={(id) => api.remove(id).then(refresh, setError)} />

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">New project</h2>
        <Folders path={path} listing={listing} onPath={setPath} />

        <p className="text-stone-500 dark:text-stone-400">
          The project gets every photo in it, subfolders included. While labelling you can work through
          them all, by label, by what a search finds, or those to review.
        </p>

        <h3 className="font-medium">2. Name the project and its classes</h3>
        <Labels
          path={path}
          reading={reading}
          onRead={() => setReading(true)}
          summary={summary}
          failed={!!error}
          sources={sources}
          onSources={setSources}
          labels={classList}
          onLabels={(chosen) => setClasses(chosen.join(', '))}
          chosenUses={chosenUses}
          onUse={(category, use) => setChosenUses({ ...chosenUses, [category]: use })}
        />
        <div className="flex flex-wrap gap-2">
          <input
            className={input}
            placeholder="Project name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <input
            className={`${input} grow`}
            placeholder="Classes to draw, comma separated"
            value={classes}
            onChange={(e) => setClasses(e.target.value)}
          />
        </div>

        <h3 className="font-medium">3. Choose where the boxes are saved</h3>
        <SaveToBoxes value={saveTo} place={place} onChange={setSaveTo} />
        <button
          className={primary}
          disabled={busy || !path || classList.length === 0 || !somewhere(saveTo)}
          onClick={create}
        >
          Start labelling
        </button>
      </section>
    </main>
  )
}

// What went wrong, with the way to the project in the way when there is one.
function Failure({ error }: { error: Error }) {
  return (
    <p className="rounded bg-red-100 dark:bg-red-950 p-2 text-red-800 dark:text-red-200">
      {error.message}
      {error instanceof RequestError && error.project && (
        <>
          .{' '}
          <a className="underline" href={`#/project/${error.project}/0`}>
            Open that project
          </a>
        </>
      )}
    </p>
  )
}

function Projects({ projects, onRemove }: { projects: Project[]; onRemove: (id: number) => void }) {
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">Projects</h2>
      {projects.length === 0 && <p className="text-stone-500 dark:text-stone-400">None yet.</p>}
      <ul className="space-y-1">
        {projects.map((p) => (
          <li key={p.id} className="flex items-center gap-3">
            <a className="font-medium underline" href={`#/project/${p.id}/0`}>
              {p.name}
            </a>
            <span className="text-stone-500 dark:text-stone-400">
              {p.done} of {p.images} labelled
              {p.drafts > 0 && `, ${p.drafts} in draft`}
            </span>
            <a className="ml-auto underline" href={`#/models?project=${p.id}`}>
              Models
            </a>
            <span className="text-stone-500 dark:text-stone-400">Export</span>
            <a className="underline" href={api.datasetUrl(p.id, 'coco')}>
              COCO
            </a>
            <a className="underline" href={api.datasetUrl(p.id, 'yolo')}>
              YOLO
            </a>
            <button
              className={button}
              onClick={() => {
                if (confirm(`Delete "${p.name}" and its boxes? Photos and saved files are kept.`))
                  onRemove(p.id)
              }}
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

// Step 1: down the drives to the folder of photos.
function Folders({
  path,
  listing,
  onPath,
}: {
  path: string
  listing: Listing | undefined
  onPath: (path: string) => void
}) {
  const parts = path ? path.split('/') : []
  return (
    <div>
      <h3 className="font-medium">1. Choose a folder</h3>
      <p className="mb-1">
        Selected:{' '}
        <button className="underline" onClick={() => onPath('')}>
          drives
        </button>
        {parts.map((part, i) => (
          <span key={parts.slice(0, i + 1).join('/')}>
            {' / '}
            <button className="underline" onClick={() => onPath(parts.slice(0, i + 1).join('/'))}>
              {part}
            </button>
          </span>
        ))}
        {listing && path && (
          <span className="text-stone-500 dark:text-stone-400"> ({listing.images} images here)</span>
        )}
      </p>
      <div className="flex max-h-40 flex-wrap gap-2 overflow-auto">
        {listing?.folders.map((folder) => (
          <button
            key={folder}
            className={button}
            onClick={() => onPath(path ? `${path}/${folder}` : folder)}
          >
            📁 {folder}
          </button>
        ))}
      </div>
    </div>
  )
}

// Classes picked from the labels the folder's photos already have.
function Labels({
  path,
  reading,
  onRead,
  summary,
  failed,
  chosenUses,
  onUse,
  ...picker
}: Omit<Parameters<typeof LabelPicker>[0], 'summary' | 'chosenAs'> & {
  chosenUses: Record<string, CategoryUse>
  onUse: (category: string, use: CategoryUse) => void
  path: string
  reading: boolean
  onRead: () => void
  summary: LabelSummary | undefined
  failed: boolean
}) {
  const uses = { ...summary?.uses, ...chosenUses }
  return (
    <>
      {!reading && (
        <button className={button} disabled={!path} onClick={onRead}>
          Choose classes from the labels in this folder
        </button>
      )}
      {reading && !summary && !failed && <p>Reading label files…</p>}
      {summary && Object.keys(uses).length > 0 && <Categories uses={uses} onChange={onUse} />}
      {summary && <LabelPicker summary={boxable(summary, uses)} chosenAs={nameOf} {...picker} />}
    </>
  )
}
