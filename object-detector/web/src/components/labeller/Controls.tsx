import type { Dispatch, SetStateAction } from 'react'
import type { Around, Project } from '../../api.ts'
import type { Box } from '../../boxes.ts'
import { button, muted, primary } from '../../styles.ts'
import type { Selected } from '../Canvas.tsx'
import { Progress } from '../Progress.tsx'

// The classes to draw with.
export function ClassBar({
  project,
  current,
  colour,
  onPick,
  onAdd,
}: {
  project: Project | undefined
  current: number
  colour: (name: string | undefined) => string
  onPick: (index: number) => void
  onAdd: () => void
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {project?.classes.map((name, i) => (
        <button
          key={name}
          className={`${button} relative pt-2 ${i === current ? 'ring-2 ring-stone-800 dark:ring-stone-100' : ''}`}
          style={{ borderLeft: `6px solid ${colour(name)}` }}
          onClick={() => onPick(i)}
        >
          {i < 9 && <kbd className="mr-1 text-stone-500 dark:text-stone-400">{i + 1}</kbd>}
          {name}
          <Progress boxes={project.class_boxes[name] ?? 0} className="absolute inset-x-1 top-0.5 h-1" />
        </button>
      ))}
      <button className={button} onClick={onAdd}>
        + class
      </button>
    </div>
  )
}

interface Confirming {
  loaded: boolean
  boxes: Box[]
  done: boolean
  notYet: string | undefined
  warned: boolean
  missing: string[]
  onFinish: (now: Box[]) => void
}

function ConfirmButtons({ loaded, boxes, done, notYet, warned, missing, onFinish }: Confirming) {
  const label = () => {
    if (done) return 'Confirmed'
    return warned && missing.length > 0 ? 'Confirm anyway' : 'Confirm'
  }
  return (
    <>
      <button
        className={button}
        disabled={!loaded || boxes.length > 0 || done}
        onClick={() => onFinish([])}
      >
        No objects here
      </button>
      <button
        className={primary}
        disabled={!!notYet}
        title={notYet ?? 'The boxes are right and complete'}
        onClick={() => onFinish(boxes)}
      >
        <kbd className="mr-1 opacity-70">c</kbd>
        {label()}
      </button>
    </>
  )
}

interface Moving {
  around: Around | undefined
  project: Project | undefined
  onGo: (to: number | null | undefined) => void
  onNextUnsure: () => void
  onNextUnlabelled: () => void
}

function MoveButtons({ around, project, onGo, onNextUnsure, onNextUnlabelled }: Moving) {
  return (
    <>
      <button className={button} disabled={around?.previous == null} onClick={() => onGo(around?.previous)}>
        ← Previous
      </button>
      <button
        className={button}
        disabled={around?.next == null}
        onClick={() => onGo(around?.next)}
      >
        Next →
      </button>
      {project?.mode.kind === 'review' ? (
        <button className={button} onClick={onNextUnsure}>
          Next to review
        </button>
      ) : (
        <button className={button} onClick={onNextUnlabelled}>
          Next unlabelled
        </button>
      )}
    </>
  )
}

export function Toolbar({
  selected,
  auto,
  onAuto,
  onTighten,
  onErase,
  ...rest
}: Confirming &
  Moving & {
    selected: Selected | undefined
    auto: boolean
    onAuto: Dispatch<SetStateAction<boolean>>
    onTighten: (id: string) => void
    onErase: () => void
  }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        className={button}
        disabled={!selected}
        onClick={() => selected && onTighten(selected.id)}
      >
        <kbd className="mr-1 text-stone-500 dark:text-stone-400">t</kbd>
        Tighten box
      </button>
      <label className="flex items-center gap-1">
        <input
          type="checkbox"
          checked={auto}
          onChange={(e) => {
            localStorage.setItem('auto-tighten', String(e.target.checked))
            onAuto(e.target.checked)
            // Or the arrow keys and Space go to the checkbox.
            e.target.blur()
          }}
        />
        Tighten as I draw
      </label>
      <button className={button} disabled={!selected} onClick={onErase}>
        Delete box
      </button>
      <ConfirmButtons {...rest} />
      <MoveButtons {...rest} />
    </div>
  )
}

export function Hint({ selected }: { selected: Selected | undefined }) {
  return (
    <p className={`text-sm ${muted}`}>
      {selected
        ? 'Box selected: drag its edges or corners to fit it, t tightens it, a class relabels it. Esc to draw more.'
        : 'Drag to draw a box. Pick the class first; click a box to change it. Wheel or the buttons zoom; to move, hold Space and drag, or turn on ✋ (m).'}
    </p>
  )
}
