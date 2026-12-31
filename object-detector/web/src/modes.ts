import type { Around, ModeKind, Project } from './api.ts'

export const MODES: { kind: ModeKind; name: string }[] = [
  { kind: 'all', name: 'Every photo' },
  { kind: 'label', name: 'By label' },
  { kind: 'similar', name: 'Find similar' },
  { kind: 'review', name: 'To review' },
]

// Where the open photo is: in the mode's own numbers, unless it is every photo.
export function whereabouts(project: Project, around: Around | undefined) {
  if (project.mode.kind === 'all') {
    return `${around?.place ?? '…'} of ${project.images} · ${project.done} labelled`
  }
  const place = around && around.place === null ? 'not one' : (around?.place ?? '…')
  return `${place} of ${project.mode_images} in this mode, ${project.mode_done} labelled · ${project.images} in the project`
}
