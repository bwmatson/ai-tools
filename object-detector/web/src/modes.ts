import type { Around, ModeKind, Project } from './api.ts'

export const MODES: { kind: ModeKind; name: string }[] = [
  { kind: 'all', name: 'Every photo' },
  { kind: 'label', name: 'By label' },
  { kind: 'similar', name: 'Find similar' },
  { kind: 'review', name: 'To review' },
  { kind: 'missing', name: 'Missing a label' },
]

// Where the open photo is: in the mode's own numbers, unless it is every photo.
export function whereabouts(project: Project, around: Around | undefined) {
  const drafts = project.drafts > 0 ? `, ${project.drafts} in draft` : ''
  if (project.mode.kind === 'all') {
    return `${around?.place ?? '…'} of ${project.images} · ${project.done} labelled${drafts}`
  }
  const place = around && around.place === null ? 'not one' : (around?.place ?? '…')
  return `${place} of ${project.mode_images} in this mode, ${project.mode_done} labelled · ${project.images} in the project${drafts}`
}
