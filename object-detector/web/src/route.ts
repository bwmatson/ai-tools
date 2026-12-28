// Pages are told apart by the hash. What Jobs and Models show is a query on it,
// as in #/jobs?project=10&kind=tune.
export function parseRoute(hash: string) {
  const [path = '', query = ''] = hash.split('?')
  const asked = new URLSearchParams(query)
  const project = Number(asked.get('project'))
  return {
    path: path || '#/',
    project: Number.isInteger(project) && project > 0 ? project : undefined,
    kind: asked.get('kind') || undefined,
  }
}

export function withFilters(path: string, { project, kind }: { project?: number; kind?: string }) {
  const query = new URLSearchParams()
  if (project) query.set('project', String(project))
  if (kind) query.set('kind', kind)
  return query.size ? `${path}?${query}` : path
}

export const withProject = (path: string, project: number | undefined) =>
  withFilters(path, { project })

// The per-project model page that Models replaced: where its address now leads.
export function moved(hash: string) {
  const old = /^#\/project\/(\d+)\/model$/.exec(hash)
  return old ? withProject('#/models', Number(old[1])) : undefined
}
