import type { ImageRecord, Project } from './api.ts'

// What the open photo is, as the server works it out when it is saved: boxes of a
// person's that aren't confirmed, or changes to a photo that was.
export function isDraft(boxes: { suggested?: boolean }[], done: boolean, confirmed: boolean) {
  return !done && (confirmed || boxes.some((b) => !b.suggested))
}

// Why the photo can't be confirmed yet; undefined when it can. Without boxes it is
// `No objects here` that does, so that a key pressed by mistake doesn't.
export function whyNot(boxes: { suggested?: boolean }[], done: boolean, confirmed: boolean) {
  if (done) return 'Already confirmed'
  if (boxes.some((b) => b.suggested)) return 'Accept or delete the suggested boxes first'
  if (boxes.length === 0 && !confirmed) return 'Draw a box, or use No objects here'
  return undefined
}

export type FileStatus = { text: string; waiting?: boolean; failed?: boolean }

// How the photo's files are doing; nothing for a project without any.
export function fileStatus(
  project: Pick<Project, 'saving'>,
  image: Pick<ImageRecord, 'revision' | 'written' | 'write_error'>,
): FileStatus | undefined {
  const { coco, yolo } = project.saving.to
  if (!(coco || yolo) || image.revision === 0) return undefined
  if (image.write_error) return { text: `Files not written: ${image.write_error}`, failed: true }
  if (image.revision > image.written) return { text: 'Files: waiting to be written', waiting: true }
  return { text: 'Files written' }
}

// The labeller says here when leaving would leave a draft behind; App asks first.
export interface Draft {
  // Why it can't be confirmed from the question, if it can't.
  whyNot: string | undefined
  // Classes its labels name that have no box.
  missing: string[]
  // False when it couldn't be saved.
  confirm: () => Promise<boolean>
}
let open: Draft | undefined
export const setOpenDraft = (draft: Draft | undefined) => {
  open = draft
}
export const openDraft = () => open
