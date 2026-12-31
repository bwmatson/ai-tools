import {
  useAnnotator,
  useSelection,
  type AnnotoriousOpenSeadragonAnnotator as Annotator,
} from '@annotorious/react'
import OpenSeadragon from 'openseadragon'
import { useEffect, useReducer, useState, type RefObject } from 'react'
import { classOf, isSuggested, type Rectangle } from '../boxes.ts'
import type { Controls } from './Canvas.tsx'

const icon = 'h-7 min-w-7 rounded px-1 hover:bg-stone-200 dark:hover:bg-stone-700'
// The bar's own height and the gap to the box's resize handles.
const ABOVE = 40

interface Props {
  classes: string[]
  controls: RefObject<Controls | undefined>
  scoreOf: (annotation: Rectangle) => string
}

// Where the bar goes beside its box, or null when the box is out of sight.
function placeBar(annotator: Annotator, { x, y, w, h }: Rectangle['target']['selector']['geometry']) {
  const viewport = annotator.viewer.viewport
  const at = (px: number, py: number) =>
    viewport.imageToViewerElementCoordinates(new OpenSeadragon.Point(px, py))
  const corner = at(x + w, y)
  const bottom = at(x + w, y + h)
  const size = annotator.viewer.viewport.getContainerSize()
  // Out of sight with its box.
  if (corner.x < 0 || at(x, y).x > size.x || bottom.y < 0 || corner.y > size.y) return null
  // Under the box when there is no room over it.
  const top = corner.y >= ABOVE ? corner.y - ABOVE : Math.min(bottom.y + 10, size.y - ABOVE)
  const right = Math.max(size.x - corner.x, 0)
  return { top: Math.max(top, 0), right: Math.min(right, size.x - 150) }
}

// The selected box's class, or the list to pick another from.
function BoxClass({
  box,
  editing,
  classes,
  score,
  onPick,
  onDone,
}: {
  box: Rectangle
  editing: boolean
  classes: string[]
  score: string
  onPick: (name: string) => void
  onDone: () => void
}) {
  if (!editing)
    return (
      <span className="px-1">
        {classOf(box)}
        {isSuggested(box) && '?'}
        <span className="text-xs text-stone-500 dark:text-stone-400">{score}</span>
      </span>
    )
  return (
    <select
      autoFocus
      aria-label="Class of the selected box"
      className="h-7 rounded bg-white dark:bg-stone-800"
      value={classOf(box)}
      onChange={(e) => {
        onPick(e.target.value)
        onDone()
      }}
      onBlur={onDone}
      onKeyDown={(e) => e.key === 'Escape' && onDone()}
    >
      {classes.map((name) => (
        <option key={name}>{name}</option>
      ))}
    </select>
  )
}

// Accept, change and delete beside the selected box. It lies over the viewer
// and not in it, so that pressing it draws nothing.
export function BoxBar({ classes, controls, scoreOf }: Props) {
  const annotator = useAnnotator<Annotator>()
  const { selected } = useSelection()
  const [, redraw] = useReducer((n: number) => n + 1, 0)
  const id = selected[0]?.annotation.id
  // The box whose class is being picked.
  const [editing, setEditing] = useState<string>()

  // Follow the photo as it zooms and moves, and the box as it changes.
  useEffect(() => {
    if (!annotator) return
    const viewer = annotator.viewer
    const events = ['update-viewport', 'animation', 'resize'] as const
    events.forEach((name) => viewer.addHandler(name, redraw))
    annotator.state.store.observe(redraw)
    return () => {
      events.forEach((name) => viewer.removeHandler(name, redraw))
      annotator.state.store.unobserve(redraw)
    }
  }, [annotator])

  const found =
    id && (annotator?.getAnnotations() as unknown as Rectangle[]).find((a) => a.id === id)
  if (!annotator || !found || !annotator.viewer.world.getItemCount()) return null

  const place = placeBar(annotator, found.target.selector.geometry)
  if (!place) return null

  return (
    <div
      role="toolbar"
      aria-label="Selected box"
      className="absolute flex items-center gap-1 rounded border border-stone-300 bg-white p-0.5 text-sm shadow dark:border-stone-600 dark:bg-stone-800"
      style={place}
    >
      <BoxClass
        box={found}
        editing={editing === id}
        classes={classes}
        score={editing === id ? '' : scoreOf(found)}
        onPick={(name) => controls.current?.setClass(found.id, name)}
        onDone={() => setEditing(undefined)}
      />
      {isSuggested(found) && (
        <button
          className={icon}
          title="Accept suggestion"
          aria-label="Accept the selected box"
          onClick={() => controls.current?.accept([found.id])}
        >
          ✓
        </button>
      )}
      <button
        className={icon}
        title="Change class"
        aria-label="Change the class of the selected box"
        onClick={() => setEditing(found.id)}
      >
        ✎
      </button>
      <button
        className={icon}
        title="Delete box"
        aria-label="Delete the selected box"
        onClick={() => controls.current?.remove(found.id)}
      >
        🗑
      </button>
    </div>
  )
}
