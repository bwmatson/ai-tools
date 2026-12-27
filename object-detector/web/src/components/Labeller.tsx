import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type ImageRecord, type Project } from '../api.ts'
import { asShown, type Box } from '../boxes.ts'
import { Canvas, type Controls, type Selected } from './Canvas.tsx'

const button = 'rounded border border-stone-300 bg-white px-3 py-1 hover:bg-stone-50 disabled:opacity-40'
const colours = ['#e11d48', '#2563eb', '#16a34a', '#d97706', '#9333ea', '#0891b2', '#db2777', '#65a30d'] as const

export function Labeller({ projectId, position }: { projectId: number; position: number }) {
  const [project, setProject] = useState<Project>()
  const [image, setImage] = useState<ImageRecord>()
  const [boxes, setBoxes] = useState<Box[]>([])
  const [done, setDone] = useState(false)
  const [selected, setSelected] = useState<Selected>()
  const [current, setCurrent] = useState(0)
  const [drawing, setDrawing] = useState(true)
  const [status, setStatus] = useState('')
  const [suggested, setSuggested] = useState(0)
  // Remounts the canvas when the boxes are replaced from outside it.
  const [redrawn, setRedrawn] = useState(0)
  const controls = useRef<Controls>(undefined)
  // What the server has for this image, and the change not yet sent to it.
  const saved = useRef('[]')
  const pending = useRef<{ position: number; boxes: Box[]; done: boolean }>(undefined)
  const timer = useRef<number>(undefined)
  // Saves go one after another, so an older one can't land on a newer one.
  const saving = useRef<Promise<unknown>>(Promise.resolve())

  const fail = (e: Error) => setStatus(e.message)

  const flush = useCallback(() => {
    clearTimeout(timer.current)
    const change = pending.current
    if (change) {
      pending.current = undefined
      saving.current = saving.current
        .then(() => api.save(projectId, change.position, change.boxes, change.done))
        .then(() => api.project(projectId))
        .then((p) => {
          setProject(p)
          setStatus('Saved')
        })
        .catch((e: Error) => setStatus(`Not saved: ${e.message}`))
    }
    return saving.current
  }, [projectId])

  const change = useCallback(
    (next: Box[], nextDone: boolean) => {
      saved.current = JSON.stringify(next)
      setBoxes(next)
      setSuggested(0)
      setDone(nextDone)
      setStatus('Saving…')
      pending.current = { position, boxes: next, done: nextDone }
      clearTimeout(timer.current)
      timer.current = window.setTimeout(flush, 300)
    },
    [position, flush],
  )

  const boxesChanged = useCallback(
    (next: Box[]) => {
      if (JSON.stringify(next) !== saved.current) change(next, next.length > 0)
    },
    [change],
  )

  useEffect(() => {
    api.project(projectId).then(setProject, fail)
  }, [projectId])

  useEffect(() => {
    let live = true
    setImage(undefined)
    setSelected(undefined)
    setStatus('')
    flush()
      .then(() => api.image(projectId, position))
      .then((found) => {
        if (!live) return
        const shown = asShown(found.boxes, found)
        saved.current = JSON.stringify(shown)
        setBoxes(shown)
        setSuggested(found.boxes.filter((b) => b.suggested).length)
        setDone(found.done)
        setImage({ ...found, boxes: shown })
      })
      .catch((e: Error) => live && fail(e))
    return () => {
      live = false
      void flush()
    }
  }, [projectId, position, flush])

  const go = useCallback(
    (to: number) => {
      if (project && to >= 0 && to < project.images) location.hash = `#/project/${projectId}/${to}`
    },
    [project, projectId],
  )

  const nextUnlabelled = () =>
    flush()
      .then(() => api.nextUnlabelled(projectId, position))
      .then(({ position: next }) => (next === null ? setStatus('Every image is labelled') : go(next)))
      .catch(fail)

  const pick = useCallback(
    (index: number) => {
      const name = project?.classes[index]
      if (!name) return
      setCurrent(index)
      if (selected) controls.current?.setClass(selected.id, name)
    },
    [project, selected],
  )

  const erase = useCallback(() => {
    if (selected) controls.current?.remove(selected.id)
  }, [selected])

  useEffect(() => {
    const actions: Record<string, () => void> = {
      Delete: erase,
      Backspace: erase,
      ArrowRight: () => go(position + 1),
      d: () => go(position + 1),
      ArrowLeft: () => go(position - 1),
      a: () => go(position - 1),
      h: () => setDrawing((was) => !was),
    }
    for (let i = 0; i < 9; i++) actions[String(i + 1)] = () => pick(i)
    const key = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.ctrlKey || e.metaKey || e.altKey) return
      const action = actions[e.key]
      if (!action) return
      // Before the viewer, which pans and zooms on some of these keys.
      e.stopPropagation()
      e.preventDefault()
      action()
    }
    addEventListener('keydown', key, true)
    return () => removeEventListener('keydown', key, true)
  }, [pick, erase, go, position])

  const colour = useCallback(
    (name: string | undefined) =>
      colours[Math.max(project?.classes.indexOf(name ?? '') ?? 0, 0) % colours.length],
    [project],
  )

  async function addClass() {
    const name = prompt('New class name')?.trim()
    if (!name || !project) return
    await api.setClasses(projectId, [...project.classes, name]).then(setProject, fail)
  }

  return (
    <div className="flex h-full flex-col gap-2 p-3">
      <header className="flex flex-wrap items-center gap-2">
        <a className="underline" href="#/">
          Projects
        </a>
        <strong>{project?.name}</strong>
        <span className="text-stone-500">
          {position + 1} / {project?.images} · {project?.done} labelled
        </span>
        <a className="underline" href={`#/project/${projectId}/model`}>
          Model
        </a>
        <span className="truncate text-stone-500">{image?.path}</span>
        <span className="ml-auto" role="status">
          {status}
        </span>
      </header>
      <div className="flex flex-wrap items-center gap-2">
        {project?.classes.map((name, i) => (
          <button
            key={name}
            className={`${button} ${i === current ? 'ring-2 ring-stone-800' : ''}`}
            style={{ borderLeft: `6px solid ${colour(name)}` }}
            onClick={() => pick(i)}
          >
            {i < 9 && <kbd className="mr-1 text-stone-500">{i + 1}</kbd>}
            {name}
          </button>
        ))}
        <button className={button} onClick={addClass}>
          + class
        </button>
        <span className="ml-auto" />
        <button className={button} onClick={() => setDrawing(!drawing)}>
          <kbd className="mr-1 text-stone-500">h</kbd>
          {drawing ? 'Drawing' : 'Moving the image'}
        </button>
        <button className={button} disabled={!selected} onClick={erase}>
          Delete box
        </button>
        <button
          className={button}
          disabled={!image || boxes.length > 0 || done}
          onClick={() => change([], true)}
        >
          No objects here
        </button>
        <button className={button} disabled={position === 0} onClick={() => go(position - 1)}>
          ← Previous
        </button>
        <button
          className={button}
          disabled={!project || position >= project.images - 1}
          onClick={() => go(position + 1)}
        >
          Next →
        </button>
        <button className={button} onClick={nextUnlabelled}>
          Next unlabelled
        </button>
      </div>
      {suggested > 0 && (
        <div className="flex items-center gap-2 rounded bg-amber-100 px-3 py-1">
          {suggested} suggested {suggested === 1 ? 'box' : 'boxes'}. Fix or delete any that are
          wrong, then accept.
          <button className={`${button} ml-auto`} onClick={() => change(boxes, true)}>
            Accept
          </button>
          <button
            className={button}
            onClick={() => {
              change([], false)
              setImage((was) => was && { ...was, boxes: [] })
              setRedrawn((n) => n + 1)
            }}
          >
            Discard
          </button>
        </div>
      )}
      <div className="flex min-h-0 grow gap-2">
        <div className="min-w-0 grow bg-stone-800">
          {project && image && image.position === position && (
            <Canvas
              key={`${position}-${redrawn}`}
              image={image}
              url={api.imageUrl(projectId, image.position)}
              drawing={drawing}
              currentClass={project.classes[current]}
              colour={colour}
              onChange={boxesChanged}
              onSelect={setSelected}
              controls={(c) => (controls.current = c)}
            />
          )}
        </div>
        <ul className="w-44 space-y-1 overflow-auto">
          {boxes.map((box, i) => (
            <li key={i} style={{ borderLeft: `6px solid ${colour(box.class_name)}` }} className="bg-white px-2">
              {box.class_name}{' '}
              <span className="text-xs text-stone-500">
                {box.width}×{box.height}
              </span>
            </li>
          ))}
          {done && boxes.length === 0 && <li className="text-stone-500">No objects</li>}
        </ul>
      </div>
    </div>
  )
}
