import { useCallback, useEffect, useRef, type Dispatch, type SetStateAction } from 'react'
import { api, type Finding, type ImageRecord, type Project } from '../../api.ts'
import type { Box } from '../../boxes.ts'

// What a save or the worker changes about a photo besides its boxes. Apart from the
// photo itself, which the canvas is drawn from.
export type Filing = Pick<ImageRecord, 'confirmed' | 'revision' | 'written' | 'write_error'>

interface Page {
  projectId: number
  position: number
  heard: (from: ImageRecord) => void
  setBoxes: Dispatch<SetStateAction<Box[]>>
  setDone: Dispatch<SetStateAction<boolean>>
  setWarned: Dispatch<SetStateAction<boolean>>
  setStatus: Dispatch<SetStateAction<string>>
  setFindings: Dispatch<SetStateAction<Finding[]>>
  setFiling: Dispatch<SetStateAction<Filing | undefined>>
  setProject: Dispatch<SetStateAction<Project | undefined>>
}

// Saves the boxes a moment after each change, one save at a time.
export function useAutosave({
  projectId,
  position,
  heard,
  setBoxes,
  setDone,
  setWarned,
  setStatus,
  setFindings,
  setFiling,
  setProject,
}: Page) {
  // What the server has for this image, and the change not yet sent to it.
  const saved = useRef('[]')
  const pending = useRef<{ position: number; boxes: Box[]; done: boolean }>(undefined)
  const timer = useRef<number>(undefined)
  // Whether the last save went through.
  const kept = useRef(true)
  // Saves go one after another, so an older one can't land on a newer one.
  const saving = useRef<Promise<unknown>>(Promise.resolve())

  const shown = useRef(position)
  useEffect(() => {
    shown.current = position
  }, [position])

  const flush = useCallback(() => {
    clearTimeout(timer.current)
    const change = pending.current
    if (change) {
      pending.current = undefined
      saving.current = saving.current
        .then(() => api.save(projectId, change.position, change.boxes, change.done))
        .then((now) => {
          kept.current = true
          if (shown.current !== change.position) return
          // A correction settles the findings it answers.
          setFindings(now.findings)
          setFiling(now)
          heard(now)
        })
        .then(() => api.project(projectId))
        .then((p) => {
          setProject(p)
          setStatus('Saved')
        })
        .catch((e: Error) => {
          kept.current = false
          setStatus(`Not saved: ${e.message}`)
        })
    }
    return saving.current
  }, [projectId, heard, setFindings, setFiling, setProject, setStatus])

  const change = useCallback(
    (next: Box[], nextDone: boolean) => {
      saved.current = JSON.stringify(next)
      setBoxes(next)
      setDone(nextDone)
      setWarned(false)
      setStatus('Saving…')
      pending.current = { position, boxes: next, done: nextDone }
      clearTimeout(timer.current)
      timer.current = window.setTimeout(flush, 300)
    },
    [position, flush, setBoxes, setDone, setWarned, setStatus],
  )

  const boxesChanged = useCallback(
    (next: Box[]) => {
      // Only a person confirming makes it labelled.
      if (JSON.stringify(next) !== saved.current) change(next, false)
    },
    [change],
  )

  // Saves the boxes as confirmed. False if that failed: then they are still a draft.
  const confirmBoxes = useCallback(
    async (now: Box[]) => {
      change(now, true)
      await flush()
      if (!kept.current) setDone(false)
      return kept.current
    },
    [change, flush, setDone],
  )

  return { saved, shown, flush, boxesChanged, confirmBoxes }
}
