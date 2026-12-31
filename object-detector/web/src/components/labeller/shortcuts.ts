import type { Dispatch, RefObject, SetStateAction } from 'react'
import type { Around } from '../../api.ts'
import type { Box } from '../../boxes.ts'
import type { Controls, Selected } from '../Canvas.tsx'

interface State {
  around: Around | undefined
  selected: Selected | undefined
  boxes: Box[]
  done: boolean
  loaded: boolean
  warned: boolean
  notYet: string | undefined
  controls: RefObject<Controls | undefined>
  erase: () => void
  go: (to: number | null | undefined) => void
  tighten: (id: string) => void
  pick: (index: number) => void
  finish: (now: Box[]) => void
  setPanning: Dispatch<SetStateAction<boolean>>
  setHand: Dispatch<SetStateAction<boolean>>
  setEnhanced: Dispatch<SetStateAction<boolean>>
  setStatus: Dispatch<SetStateAction<string>>
}

// What each key does.
export function shortcuts(s: State) {
  const actions: Record<string, () => void> = {
    Delete: s.erase,
    Backspace: s.erase,
    Escape: () => s.controls.current?.deselect(),
    ArrowRight: () => s.go(s.around?.next),
    d: () => s.go(s.around?.next),
    ArrowLeft: () => s.go(s.around?.previous),
    a: () => s.go(s.around?.previous),
    ' ': () => s.setPanning(true),
    t: () => s.selected && s.tighten(s.selected.id),
    m: () => s.setHand((on) => !on),
    e: () => s.setEnhanced((on) => !on),
    // Again after the warning on a photo with nothing on it, as its button would.
    c: () =>
      !s.notYet || (s.warned && s.loaded && !s.done && s.boxes.length === 0)
        ? s.finish(s.boxes)
        : s.setStatus(s.notYet!),
  }
  for (let i = 0; i < 9; i++) actions[String(i + 1)] = () => s.pick(i)
  return actions
}
