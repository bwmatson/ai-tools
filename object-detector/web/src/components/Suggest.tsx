import { useEffect, useState } from 'react'
import { api, type Job, type Project } from '../api.ts'
import { active } from '../jobs.ts'
import { trialOf, withChoices } from '../trial.ts'
import { Trial } from './Trial.tsx'

const button = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-3 py-1 hover:bg-stone-50 dark:hover:bg-stone-700 disabled:opacity-40'
const input = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-2 py-1'
const muted = 'text-stone-500 dark:text-stone-400'

// Suggest boxes: how each class is described, a trial on a few photos, then a run.
export function Suggest({
  project,
  jobs,
  onProject,
  start,
  onError,
}: {
  project: Project
  jobs: Job[]
  onProject: (project: Project) => void
  start: (params: object) => Promise<unknown>
  onError: (message: string) => void
}) {
  const saved = project.class_hints
  const [prompts, setPrompts] = useState<Record<string, string>>(() =>
    Object.fromEntries(project.classes.map((name) => [name, saved[name]?.prompt ?? ''])),
  )
  const [limit, setLimit] = useState(100)
  const [modeOnly, setModeOnly] = useState(false)
  const mode_only = modeOnly && project.mode.kind !== 'all'
  const trials = jobs.filter((j) => j.kind === 'suggest' && j.params.trial)
  const trying = trials.some(active)
  const running = jobs.some((j) => j.kind === 'suggest' && active(j))
  const latest = trials.find((j) => trialOf(j))
  const result = trialOf(latest)
  const [chosen, setChosen] = useState<Record<string, number>>({})
  // Another model's confidences are on another scale.
  useEffect(() => setChosen({}), [result?.key])
  const kept = Object.fromEntries(
    project.classes.flatMap((name) => {
      const own = result && saved[name]?.thresholds[result.key]
      return own ? [[name, own]] : []
    }),
  )
  const thresholds: Record<string, number> = { ...result?.thresholds, ...kept, ...chosen }

  // What was moved here is saved for the model that was tried.
  const hints = () => withChoices(saved, project.classes, prompts, result?.key, chosen)
  const save = () => api.setHints(project.id, hints()).then(onProject)
  const run = (work: Promise<unknown>) => void work.catch((e: Error) => onError(e.message))

  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">Suggest boxes</h2>
      <p className={muted}>
        On unlabelled photos, with the champion model, or before there is one by searching for each
        class by its description. {project.unsearched} {project.unsearched === 1 ? 'photo has' : 'photos have'} not
        been searched yet. Photos searched before are searched again only when the model, a
        description or a threshold has changed.
      </p>
      <details>
        <summary className="cursor-pointer underline">Describe the classes</summary>
        <p className={`py-1 text-sm ${muted}`}>
          What each looks like, in a few words: “orange clownfish” rather than “fish type 2”. Left
          empty, the name is used. A champion doesn't read them. To say that a label in the
          photos' files means one of these classes, use the labeller's list of labels.
        </p>
        <ul className="space-y-1">
          {project.classes.map((name) => (
            <li key={name}>
              <label className="flex items-center gap-2">
                <span className="w-32 truncate">{name}</span>
                <input
                  className={`${input} grow`}
                  maxLength={200}
                  placeholder={name}
                  value={prompts[name] ?? ''}
                  onChange={(e) => setPrompts({ ...prompts, [name]: e.target.value })}
                />
              </label>
            </li>
          ))}
        </ul>
      </details>
      <div className="flex flex-wrap items-center gap-2">
        <button
          className={button}
          disabled={running}
          onClick={() => run(start({ trial: true, hints: hints(), mode_only }))}
        >
          {trying ? 'Trying…' : result ? 'Try again' : 'Try on 12 photos'}
        </button>
        <label>
          At most{' '}
          <input
            className={`${input} w-24`}
            type="number"
            min={1}
            max={5000}
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
          />{' '}
          photos
        </label>
        <button className={button} disabled={running} onClick={() => run(save().then(() => start({ limit, mode_only })))}>
          Save and suggest
        </button>
        {project.mode.kind !== 'all' && (
          <label>
            <input type="checkbox" checked={modeOnly} onChange={(e) => setModeOnly(e.target.checked)} />{' '}
            Only the {project.mode_images} photos of the labeller's mode
          </label>
        )}
        <button className={button} onClick={() => run(save())}>
          Save only
        </button>
      </div>
      {result && (
        <>
          <p className={`text-sm ${muted}`}>
            Tried with {result.model}; nothing is on the photos yet. Move a slider until the right
            boxes stay and the wrong ones go, then save.
          </p>
          <Trial
            projectId={project.id}
            classes={project.classes}
            result={result}
            thresholds={thresholds}
            onThreshold={(name, value) => setChosen({ ...chosen, [name]: value })}
          />
        </>
      )}
    </section>
  )
}
