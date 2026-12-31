import { useCallback, useEffect, useState } from 'react'
import { api, type LabelSummary, type ModeKind, type NewMode, type Project } from '../api.ts'
import { MODES } from '../modes.ts'
import { LabelPicker } from './LabelPicker.tsx'
import { Similar } from './Similar.tsx'

const button = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-3 py-1 hover:bg-stone-50 dark:hover:bg-stone-700 disabled:opacity-40'
const primary = 'rounded bg-stone-800 px-3 py-1 text-white dark:bg-stone-200 dark:text-stone-900 disabled:opacity-40'

// Which of the project's photos to work through. By label and Find similar open a
// panel to choose them; the others switch at once.
export function Modes({
  project,
  onMode,
  onRefresh,
}: {
  project: Project
  onMode: (mode: NewMode) => Promise<boolean>
  onRefresh: () => void
}) {
  const [open, setOpen] = useState<ModeKind>()
  const { mode } = project
  // Photos with a label that has no box, for the button. Looked up again when what
  // is labelled changes.
  const [missing, setMissing] = useState(0)
  useEffect(() => {
    let live = true
    api.missing(project.id).then(
      ({ photos }) => live && setMissing(photos),
      () => {},
    )
    return () => {
      live = false
    }
  }, [project])
  const choose = (kind: ModeKind) => {
    if (kind === 'label' || kind === 'similar') setOpen(open === kind ? undefined : kind)
    else {
      setOpen(undefined)
      void onMode({ kind })
    }
  }
  const enter = (next: NewMode) => void onMode(next).then((done) => done && setOpen(undefined))
  const about =
    mode.kind === 'label' ? mode.labels.join(', ') : mode.kind === 'similar' ? mode.words || 'examples' : ''

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        {MODES.map(({ kind, name }) => (
          <button
            key={kind}
            aria-pressed={mode.kind === kind}
            aria-expanded={kind === 'label' || kind === 'similar' ? open === kind : undefined}
            className={mode.kind === kind ? primary : button}
            onClick={() => choose(kind)}
          >
            {name}
            {kind === 'review' && project.to_review > 0 && ` (${project.to_review})`}
            {kind === 'missing' && missing > 0 && ` (${missing})`}
          </button>
        ))}
        {about && <span className="max-w-md truncate text-stone-500 dark:text-stone-400">{about}</span>}
        <button
          className={`${button} ml-auto`}
          title="Add photos put in the folder since, and read the label files again"
          onClick={onRefresh}
        >
          Refresh folder
        </button>
      </div>
      {open && (
        <div className="mt-2 max-h-[60vh] overflow-auto rounded border border-stone-300 p-3 dark:border-stone-600">
          {open === 'label' ? (
            <ByLabel project={project} onChosen={enter} />
          ) : (
            <BySearch project={project} onChosen={enter} />
          )}
        </div>
      )}
    </div>
  )
}

function ByLabel({ project, onChosen }: { project: Project; onChosen: (mode: NewMode) => void }) {
  const now = project.mode.kind === 'label' ? project.mode : undefined
  const [labels, setLabels] = useState(now?.labels ?? [])
  const [sources, setSources] = useState(now?.sources ?? [])
  const [summary, setSummary] = useState<LabelSummary>()
  const [error, setError] = useState('')
  useEffect(() => {
    let live = true
    api.projectLabels(project.id, sources).then(
      (found) => live && setSummary(found),
      (e: Error) => live && setError(e.message),
    )
    return () => {
      live = false
    }
  }, [project.id, sources])
  if (error) return <p className="text-red-700 dark:text-red-400">{error}</p>
  if (!summary) return <p>Reading the labels…</p>
  return (
    <div className="space-y-2">
      <LabelPicker
        summary={summary}
        sources={sources}
        onSources={setSources}
        labels={labels}
        onLabels={setLabels}
      />
      <button
        className={primary}
        disabled={labels.length === 0}
        onClick={() => onChosen({ kind: 'label', labels, sources })}
      >
        Work through photos with {labels.length > 1 ? 'any of these' : 'this label'}
      </button>
    </div>
  )
}

function BySearch({ project, onChosen }: { project: Project; onChosen: (mode: NewMode) => void }) {
  const [found, setFound] = useState<{ paths: string[]; words: string }>({ paths: [], words: '' })
  const keep = useCallback((paths: string[], words: string) => setFound({ paths, words }), [])
  return (
    <div className="space-y-2">
      <Similar folder={project.folder} onChosen={keep} />
      <button
        className={primary}
        disabled={found.paths.length === 0}
        onClick={() => onChosen({ kind: 'similar', ...found })}
      >
        Work through these {found.paths.length || ''} photos, best match first
      </button>
    </div>
  )
}
