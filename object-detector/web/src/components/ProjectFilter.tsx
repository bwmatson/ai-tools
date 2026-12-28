import type { Project } from '../api.ts'
import { withFilters } from '../route.ts'

// Which project a page shows, kept in its address.
export function ProjectFilter({
  path,
  projects,
  chosen,
  kind,
}: {
  path: string
  projects: Project[]
  chosen: number | undefined
  // The page's other filter, kept when this one changes.
  kind?: string
}) {
  return (
    <label className="flex items-center gap-2">
      Project
      <select
        className="rounded border border-stone-300 bg-white px-2 py-1 dark:border-stone-600 dark:bg-stone-800"
        value={chosen ?? ''}
        onChange={(e) =>
          (location.hash = withFilters(path, { project: Number(e.target.value) || undefined, kind }))
        }
      >
        <option value="">All projects</option>
        {projects.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
    </label>
  )
}
