import { useEffect, useState } from 'react'
import { api, type CategoryUse, type Project } from '../api.ts'
import { input, muted } from '../styles.ts'

const USES: [CategoryUse, string][] = [
  ['box', 'Things to box'],
  ['context', 'Context'],
  ['ignore', 'Ignore'],
]

// What each category of label does. Context is kept and shown, but needs no box.
export function Categories({
  uses,
  disabled,
  onChange,
}: {
  uses: Record<string, CategoryUse>
  disabled?: boolean
  onChange: (category: string, use: CategoryUse) => void
}) {
  return (
    <div className="space-y-1">
      <p className={`text-sm ${muted}`}>
        Label categories. Context is shown, filterable and exported, but never needs a box.
      </p>
      <ul className="flex flex-wrap gap-3">
        {Object.entries(uses).map(([category, use]) => (
          <li key={category}>
            <label className="flex items-center gap-1">
              {category}
              <select
                className={input}
                value={use}
                disabled={disabled}
                onChange={(e) => onChange(category, e.target.value as CategoryUse)}
              >
                {USES.map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          </li>
        ))}
      </ul>
    </div>
  )
}

// The categories a project's labels have, changed where they are shown.
export function ProjectCategories({
  project,
  onProject,
  onError,
}: {
  project: Project | undefined
  onProject: (project: Project) => void
  onError: (message: string) => void
}) {
  const [uses, setUses] = useState<Record<string, CategoryUse>>({})
  const id = project?.id
  useEffect(() => {
    if (id === undefined) return
    api.projectLabels(id, []).then(
      (found) => setUses(found?.uses ?? {}),
      (e: Error) => onError(e.message),
    )
    // `onError` is new on every render, and would read the labels again each time.
  }, [id])
  if (!project || Object.keys(uses).length === 0) return null
  const change = (category: string, use: CategoryUse) => {
    onError('')
    api.setCategories(project.id, { ...project.categories, [category]: use }).then(
      (now) => {
        onProject(now)
        setUses((before) => ({ ...before, [category]: use }))
      },
      (e: Error) => onError(e.message),
    )
  }
  return <Categories uses={uses} onChange={change} />
}
