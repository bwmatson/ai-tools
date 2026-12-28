import { useEffect, useState } from 'react'
import { api, type LabelSummary, type Listing, type Project } from '../api.ts'
import { Similar } from './Similar.tsx'

const button = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-3 py-1 hover:bg-stone-50 dark:hover:bg-stone-700 disabled:opacity-40'
const primary = 'rounded bg-stone-800 px-3 py-1 text-white dark:bg-stone-200 dark:text-stone-900 disabled:opacity-40'
const input = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-2 py-1'

const toggle = (list: string[], item: string) =>
  list.includes(item) ? list.filter((i) => i !== item) : [...list, item]

export function Home() {
  const [projects, setProjects] = useState<Project[]>([])
  const [listing, setListing] = useState<Listing>()
  const [path, setPath] = useState('')
  const [mode, setMode] = useState<'all' | 'labels' | 'similar'>('all')
  const [summary, setSummary] = useState<LabelSummary>()
  const [sources, setSources] = useState<string[]>([])
  const [labels, setLabels] = useState<string[]>([])
  const [search, setSearch] = useState('')
  const [reading, setReading] = useState(false)
  const [name, setName] = useState('')
  const [classes, setClasses] = useState('')
  const [busy, setBusy] = useState(false)
  const [similar, setSimilar] = useState<string[]>([])
  const [error, setError] = useState('')

  const fail = (e: Error) => setError(e.message)
  const refresh = () => api.projects().then(setProjects, fail)

  useEffect(() => {
    void refresh()
  }, [])

  useEffect(() => {
    setSummary(undefined)
    setLabels([])
    setSources([])
    setReading(false)
    setSimilar([])
    setError('')
    api.folders(path).then(setListing, fail)
  }, [path])

  useEffect(() => {
    if (mode !== 'labels' || !reading) return
    let current = true
    setBusy(true)
    api
      .labels(path, sources)
      .then((found) => current && setSummary(found), fail)
      .finally(() => current && setBusy(false))
    return () => {
      current = false
    }
  }, [mode, path, sources, reading])

  const classList = classes.split(',').map((c) => c.trim()).filter(Boolean)

  async function create() {
    setBusy(true)
    setError('')
    try {
      const made = await api.create({
        name: name.trim() || path || 'images',
        folder: path,
        classes: classList,
        filter: mode === 'labels' ? { labels, sources } : undefined,
        paths: mode === 'similar' ? similar : undefined,
      })
      location.hash = `#/project/${made.id}/0`
    } catch (e) {
      fail(e as Error)
    } finally {
      setBusy(false)
    }
  }

  const parts = path ? path.split('/') : []
  const shown = (summary?.labels ?? []).filter(([label]) =>
    label.toLowerCase().includes(search.toLowerCase()),
  )

  return (
    <main className="mx-auto max-w-3xl space-y-8 p-6">
      {error && <p className="rounded bg-red-100 dark:bg-red-950 p-2 text-red-800 dark:text-red-200">{error}</p>}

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
                  if (confirm(`Delete "${p.name}" and its boxes? Photos are kept.`))
                    api.remove(p.id).then(refresh, fail)
                }}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">New project</h2>
        <div>
          <h3 className="font-medium">1. Choose a folder</h3>
          <p className="mb-1">
            Selected:{' '}
            <button className="underline" onClick={() => setPath('')}>
              drives
            </button>
            {parts.map((part, i) => (
              <span key={parts.slice(0, i + 1).join('/')}>
                {' / '}
                <button className="underline" onClick={() => setPath(parts.slice(0, i + 1).join('/'))}>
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
                onClick={() => setPath(path ? `${path}/${folder}` : folder)}
              >
                📁 {folder}
              </button>
            ))}
          </div>
        </div>

        <h3 className="font-medium">2. Choose the images</h3>
        <div className="flex gap-4">
          <label>
            <input type="radio" checked={mode === 'all'} onChange={() => setMode('all')} /> Every
            image, subfolders included
          </label>
          <label>
            <input type="radio" checked={mode === 'labels'} onChange={() => setMode('labels')} />{' '}
            Pick by label
          </label>
          <label>
            <input type="radio" checked={mode === 'similar'} onChange={() => setMode('similar')} />{' '}
            Find similar
          </label>
        </div>

        {mode === 'labels' && !reading && (
          <button className={button} disabled={!path} onClick={() => setReading(true)}>
            Read the labels in this folder
          </button>
        )}
        {mode === 'labels' && busy && !summary && <p>Reading label files…</p>}
        {mode === 'labels' && summary && (
          <div className="space-y-2">
            <p className="text-stone-500 dark:text-stone-400">
              {summary.with_labels} of {summary.images} images have labels
              {summary.unreadable > 0 && `; ${summary.unreadable} label files could not be read`}.
            </p>
            {summary.sources.some(Boolean) && (
              <div className="flex flex-wrap gap-3">
                Sources:
                {summary.sources.map((source) => (
                  <label key={source}>
                    <input
                      type="checkbox"
                      checked={sources.includes(source)}
                      onChange={() => setSources(toggle(sources, source))}
                    />{' '}
                    {source || '(none)'}
                  </label>
                ))}
                <span className="text-stone-500 dark:text-stone-400">none ticked means all</span>
              </div>
            )}
            <input
              className={input}
              placeholder="Search labels"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <div className="flex max-h-60 flex-wrap gap-2 overflow-auto">
              {shown.map(([label, count]) => (
                <button
                  key={label}
                  className={labels.includes(label) ? primary : button}
                  onClick={() => setLabels(toggle(labels, label))}
                >
                  {label} ({count})
                </button>
              ))}
            </div>
          </div>
        )}

        {mode === 'similar' && <Similar key={path} folder={path} onChosen={setSimilar} />}

        <h3 className="font-medium">3. Name the project and its classes</h3>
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
          <button
            className={primary}
            disabled={
              busy || !path || classList.length === 0 || (mode === 'labels' && labels.length === 0) ||
              (mode === 'similar' && similar.length === 0)
            }
            onClick={create}
          >
            Start labelling
          </button>
        </div>
      </section>
    </main>
  )
}
