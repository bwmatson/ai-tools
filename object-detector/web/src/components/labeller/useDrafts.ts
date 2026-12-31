import { useEffect, type Dispatch, type SetStateAction } from 'react'
import { api, type Clue, type ImageRecord, type Project } from '../../api.ts'
import type { Box } from '../../boxes.ts'
import { unsettled } from '../../clues.ts'
import { fileStatus, isDraft, setOpenDraft, whyNot } from '../../drafts.ts'
import type { Filing } from './useAutosave.ts'

export interface Photo {
  image: ImageRecord | undefined
  position: number
  boxes: Box[]
  done: boolean
  filing: Filing | undefined
  clues: Clue[]
  absent: string[]
}

// Where the open photo stands: whether it can be shown, confirmed or left.
export function standing({ image, position, boxes, done, filing, clues, absent }: Photo) {
  // Not when its boxes couldn't be read: it would look like a photo without any.
  const loaded = image?.position === position && !image.read_error
  const confirmed = !!filing?.confirmed
  return {
    loaded,
    notYet: loaded ? whyNot(boxes, done, confirmed) : 'Loading',
    draft: loaded && isDraft(boxes, done, confirmed),
    missing: loaded ? unsettled(clues, boxes, absent) : [],
  }
}

// App asks before leaving a draft; closing the tab can only show the browser's words.
export function useDraftGuard({
  draft,
  notYet,
  boxes,
  clues,
  absent,
  confirmBoxes,
}: {
  draft: boolean
  notYet: string | undefined
  boxes: Box[]
  clues: Clue[]
  absent: string[]
  confirmBoxes: (now: Box[]) => Promise<boolean>
}) {
  useEffect(() => {
    if (!draft) return
    setOpenDraft({
      whyNot: notYet,
      missing: unsettled(clues, boxes, absent),
      confirm: () => confirmBoxes(boxes),
    })
    const closing = (e: BeforeUnloadEvent) => e.preventDefault()
    addEventListener('beforeunload', closing)
    return () => {
      setOpenDraft(undefined)
      removeEventListener('beforeunload', closing)
    }
  }, [draft, notYet, boxes, clues, absent, confirmBoxes])
}

// How the files are doing, looked at again while the worker has still to write them.
export function useFiles({
  project,
  filing,
  loaded,
  projectId,
  position,
  setFiling,
}: {
  project: Project | undefined
  filing: Filing | undefined
  loaded: boolean
  projectId: number
  position: number
  setFiling: Dispatch<SetStateAction<Filing | undefined>>
}) {
  const files = project && filing && loaded ? fileStatus(project, filing) : undefined
  const waiting = !!files?.waiting
  useEffect(() => {
    if (!waiting) return
    let live = true
    const look = () =>
      api.image(projectId, position).then(
        (now) => live && setFiling(now),
        () => {},
      )
    const every = window.setInterval(look, 3000)
    return () => {
      live = false
      clearInterval(every)
    }
  }, [waiting, projectId, position, setFiling])
  return files
}
