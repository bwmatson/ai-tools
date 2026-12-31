import { useCallback, useEffect, useRef, useState, type Dispatch, type RefObject, type SetStateAction } from 'react'
import { api, type Around, type Clue, type Finding, type ImageRecord, type Project } from '../../api.ts'
import { asShown, type Box } from '../../boxes.ts'
import type { Selected } from '../Canvas.tsx'
import type { Filing } from './useAutosave.ts'

// Bumped to read the photo again when a run has put suggestions on it.
export function useReload(suggesting: boolean) {
  const [reload, setReload] = useState(0)
  const wasSuggesting = useRef(false)
  useEffect(() => {
    if (wasSuggesting.current && !suggesting) setReload((n) => n + 1)
    wasSuggesting.current = suggesting
  }, [suggesting])
  return { reload, readAgain: () => setReload((n) => n + 1) }
}

// What the photo's own labels say, and the classes said not to be there.
export function useHeard() {
  const [clues, setClues] = useState<Clue[]>([])
  const [absent, setAbsent] = useState<string[]>([])
  const [context, setContext] = useState<string[]>([])
  const heard = useCallback((from: ImageRecord) => {
    setContext(from.context ?? [])
    setClues(from.clues)
    setAbsent(from.absent)
  }, [])
  return { clues, absent, context, heard }
}

// The project, and the photos before and after this one in its mode.
export function useProjectAround(
  projectId: number,
  position: number,
  setProject: Dispatch<SetStateAction<Project | undefined>>,
  fail: (e: Error) => void,
) {
  const [around, setAround] = useState<Around>()

  useEffect(() => {
    api.project(projectId).then(setProject, fail)
  }, [projectId])

  useEffect(() => {
    let live = true
    setAround(undefined)
    api.around(projectId, position).then((found) => live && setAround(found), fail)
    return () => {
      live = false
    }
  }, [projectId, position])

  return { around, setAround }
}

interface Photo {
  projectId: number
  position: number
  reload: number
  flush: () => Promise<unknown>
  heard: (from: ImageRecord) => void
  fail: (e: Error) => void
  saved: RefObject<string>
  setImage: Dispatch<SetStateAction<ImageRecord | undefined>>
  setSelected: Dispatch<SetStateAction<Selected | undefined>>
  setEditing: Dispatch<SetStateAction<number | undefined>>
  setStatus: Dispatch<SetStateAction<string>>
  setWarned: Dispatch<SetStateAction<boolean>>
  setBoxes: Dispatch<SetStateAction<Box[]>>
  setKnown: Dispatch<SetStateAction<Box[]>>
  setFindings: Dispatch<SetStateAction<Finding[]>>
  setDone: Dispatch<SetStateAction<boolean>>
  setFiling: Dispatch<SetStateAction<Filing | undefined>>
}

// Reads the photo, after saving what was drawn on the one before; saves again on the way out.
export function usePhotoLoad({
  projectId,
  position,
  reload,
  flush,
  heard,
  fail,
  saved,
  setImage,
  setSelected,
  setEditing,
  setStatus,
  setWarned,
  setBoxes,
  setKnown,
  setFindings,
  setDone,
  setFiling,
}: Photo) {
  useEffect(() => {
    let live = true
    setImage(undefined)
    setSelected(undefined)
    setEditing(undefined)
    setStatus('')
    setWarned(false)
    flush()
      .then(() => api.image(projectId, position))
      .then((found) => {
        if (!live) return
        const shown = asShown(found.boxes, found)
        saved.current = JSON.stringify(shown)
        setBoxes(shown)
        setKnown(found.boxes)
        setFindings(found.findings)
        setDone(found.done)
        setFiling(found)
        heard(found)
        setImage({ ...found, boxes: shown })
      })
      .catch((e: Error) => live && fail(e))
    return () => {
      live = false
      void flush()
    }
  }, [projectId, position, flush, reload, heard])
}
