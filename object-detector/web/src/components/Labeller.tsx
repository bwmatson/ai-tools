import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Around, type Clue, type Finding, type ImageRecord, type NewMode, type Project } from '../api.ts'
import { active, useJobs } from '../jobs.ts'
import { Progress } from './Progress.tsx'
import { Modes } from './Modes.tsx'
import { whereabouts } from '../modes.ts'
import { ADDED_HERE, unsettled } from '../clues.ts'
import { Clues } from './Clues.tsx'
import { fileStatus, isDraft, setOpenDraft, whyNot } from '../drafts.ts'
import { colourOf } from '../colours.ts'
import { REVIEW_BELOW, asShown, indexOver, sameAs, type Box } from '../boxes.ts'
import { Canvas, type Controls, type Selected } from './Canvas.tsx'

const button = 'rounded border border-stone-300 dark:border-stone-600 bg-white dark:bg-stone-800 px-3 py-1 hover:bg-stone-50 dark:hover:bg-stone-700 disabled:opacity-40'
const primary = 'rounded bg-stone-800 px-3 py-1 text-white dark:bg-stone-200 dark:text-stone-900 disabled:opacity-40'
const icon = 'rounded px-1 hover:bg-stone-200 dark:hover:bg-stone-700'

// What a save or the worker changes about a photo besides its boxes. Apart from the
// photo itself, which the canvas is drawn from.
type Filing = Pick<ImageRecord, 'confirmed' | 'revision' | 'written' | 'write_error'>

export function Labeller({ projectId, position }: { projectId: number; position: number }) {
  const [project, setProject] = useState<Project>()
  const [image, setImage] = useState<ImageRecord>()
  // The photos before and after this one in the project's mode.
  const [around, setAround] = useState<Around>()
  const [boxes, setBoxes] = useState<Box[]>([])
  const [done, setDone] = useState(false)
  const [selected, setSelected] = useState<Selected>()
  const [current, setCurrent] = useState(0)
  // While Space is held, dragging moves the photo instead of drawing.
  const [panning, setPanning] = useState(false)
  // The same, switched on until switched off.
  const [hand, setHand] = useState(false)
  const [enhanced, setEnhanced] = useState(false)
  const [status, setStatus] = useState('')
  // Tighten each box as it is drawn; remembered.
  const [auto, setAuto] = useState(() => localStorage.getItem('auto-tighten') === 'true')
  const controls = useRef<Controls>(undefined)
  // The photo's boxes as the server has them, for their scores.
  const [known, setKnown] = useState<Box[]>([])
  // What the champion is sure of that isn't labelled.
  const [findings, setFindings] = useState<Finding[]>([])
  const { jobs, worker, refresh } = useJobs(projectId)
  const job = jobs.find(active) ?? jobs[0]
  const suggesting = jobs.some((j) => j.kind === 'suggest' && !j.params.trial && active(j))
  // Bumped to read the photo again when a run has put suggestions on it.
  const [reload, setReload] = useState(0)
  const wasSuggesting = useRef(false)
  useEffect(() => {
    if (wasSuggesting.current && !suggesting) setReload((n) => n + 1)
    wasSuggesting.current = suggesting
  }, [suggesting])
  // The listed box whose class is being changed.
  const [editing, setEditing] = useState<number>()
  // What the server has for this image, and the change not yet sent to it.
  const saved = useRef('[]')
  const pending = useRef<{ position: number; boxes: Box[]; done: boolean }>(undefined)
  const timer = useRef<number>(undefined)
  const [filing, setFiling] = useState<Filing>()
  // What the photo's own labels say, and the classes said not to be there.
  const [clues, setClues] = useState<Clue[]>([])
  const [absent, setAbsent] = useState<string[]>([])
  const heard = useCallback((from: ImageRecord) => {
    setClues(from.clues)
    setAbsent(from.absent)
  }, [])
  // Confirm was pressed with labels that have no box: pressing it again goes on.
  const [warned, setWarned] = useState(false)
  // Whether the last save went through.
  const kept = useRef(true)
  // Saves go one after another, so an older one can't land on a newer one.
  const saving = useRef<Promise<unknown>>(Promise.resolve())

  const shown = useRef(position)
  useEffect(() => {
    shown.current = position
  }, [position])

  const fail = (e: Error) => setStatus(e.message)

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
  }, [projectId, heard])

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
    [position, flush],
  )

  const boxesChanged = useCallback(
    (next: Box[]) => {
      // Only a person confirming makes it labelled.
      if (JSON.stringify(next) !== saved.current) change(next, false)
    },
    [change],
  )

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

  const go = useCallback(
    (to: number | null | undefined) => {
      if (to != null) location.hash = `#/project/${projectId}/${to}`
    },
    [projectId],
  )

  const nextUnlabelled = () =>
    flush()
      .then(() => api.nextUnlabelled(projectId, position))
      .then(({ position: next }) => {
        if (next === null) setStatus('Every photo here is labelled')
        else if (next === position) setStatus('Only this photo is left to label')
        else go(next)
      })
      .catch(fail)

  // Not when its boxes couldn't be read: it would look like a photo without any.
  const loaded = image?.position === position && !image.read_error
  const confirmed = !!filing?.confirmed
  const notYet = loaded ? whyNot(boxes, done, confirmed) : 'Loading'
  const draft = loaded && isDraft(boxes, done, confirmed)
  const missing = loaded ? unsettled(clues, boxes, absent) : []

  // Saves the boxes as confirmed. False if that failed: then they are still a draft.
  const confirmBoxes = useCallback(
    async (now: Box[]) => {
      change(now, true)
      await flush()
      if (!kept.current) setDone(false)
      return kept.current
    },
    [change, flush],
  )

  // Then on to the next photo with something to do.
  const finish = (now: Box[]) => {
    if (missing.length > 0 && !warned) {
      setWarned(true)
      return
    }
    void confirmBoxes(now).then((ok) => {
      if (!ok) return
      if (project?.mode.kind === 'review') return nextUnsure()
      if (project?.mode.kind !== 'missing') return nextUnlabelled()
      // Some of these are labelled already, and are here for the label.
      if (around?.next == null) setStatus('That was the last photo of this mode')
      else go(around.next)
    })
  }

  // What a person knows beside the boxes. Kept at once: it isn't part of the draft.
  const added = clues.flatMap((c) =>
    c.class_name && c.sources.includes(ADDED_HERE) ? [c.class_name] : [],
  )
  const say = (nowAbsent: string[], nowAdded: string[]) => {
    setWarned(false)
    return flush()
      .then(() => api.setClues(projectId, position, nowAbsent, nowAdded))
      .then((now) => {
        if (shown.current === now.position) heard(now)
        return api.project(projectId).then(setProject)
      })
      .catch(fail)
  }
  // After a change to the classes: what the labels say depends on them.
  const listen = (changed: Promise<Project>) =>
    changed
      .then((now) => {
        setProject(now)
        return api.image(projectId, position)
      })
      .then((now) => shown.current === now.position && heard(now))
      .catch(fail)

  // App asks before leaving a draft; closing the tab can only show the browser's words.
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

  // The worker writes the files a moment later.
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
  }, [waiting, projectId, position])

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

  const tighten = useCallback(
    (id: string) => {
      const drawn = controls.current?.boxOf(id)
      if (!drawn) return
      setStatus('Tightening…')
      api.tighten(projectId, position, drawn).then(
        (found) => {
          // Not if it has been moved, removed or left behind in the meantime.
          const now = controls.current?.boxOf(id)
          if (JSON.stringify(now) !== JSON.stringify(drawn)) return
          const { x, y, width, height } = found
          controls.current?.replace(id, { ...drawn, x, y, width, height })
        },
        (e: Error) => setStatus(`Not tightened: ${e.message}`),
      )
    },
    [projectId, position],
  )

  useEffect(() => {
    const actions: Record<string, () => void> = {
      Delete: erase,
      Backspace: erase,
      Escape: () => controls.current?.deselect(),
      ArrowRight: () => go(around?.next),
      d: () => go(around?.next),
      ArrowLeft: () => go(around?.previous),
      a: () => go(around?.previous),
      ' ': () => setPanning(true),
      t: () => selected && tighten(selected.id),
      m: () => setHand((on) => !on),
      e: () => setEnhanced((on) => !on),
      // Again after the warning on a photo with nothing on it, as its button would.
      c: () =>
        !notYet || (warned && loaded && !done && boxes.length === 0)
          ? finish(boxes)
          : setStatus(notYet),
    }
    for (let i = 0; i < 9; i++) actions[String(i + 1)] = () => pick(i)
    const key = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLSelectElement || document.querySelector('dialog[open]')) return
      if ((e.target instanceof HTMLInputElement && e.target.type !== 'checkbox') || e.ctrlKey || e.metaKey || e.altKey) return
      const action = actions[e.key]
      if (!action) return
      // Before the viewer, which pans and zooms on some of these keys.
      e.stopPropagation()
      e.preventDefault()
      action()
    }
    // Also when the window loses focus with Space still down.
    const released = (e: Event) => {
      if (e instanceof KeyboardEvent) {
        if (e.key !== ' ' || document.querySelector('dialog[open]')) return
        // A focused button would be pressed.
        e.preventDefault()
      }
      setPanning(false)
    }
    addEventListener('keydown', key, true)
    addEventListener('keyup', released, true)
    addEventListener('blur', released)
    return () => {
      removeEventListener('keydown', key, true)
      removeEventListener('keyup', released, true)
      removeEventListener('blur', released)
    }
  })

  const colour = useCallback(
    (name: string | undefined) => colourOf(project?.classes ?? [], name),
    [project],
  )

  // Do something to the box listed at `index`.
  const suggested = boxes.filter((b) => b.suggested).length

  const confirm = (box: Box) =>
    flush()
      .then(() => api.reviewed(projectId, position, box))
      .then((found) => {
        setKnown(found.boxes)
        return api.project(projectId).then(setProject)
      })
      .catch(fail)

  const nextUnsure = () =>
    flush()
      .then(() => api.nextUnsure(projectId, position))
      .then(({ position: next }) => (next === null ? setStatus('Nothing left to review') : go(next)))
      .catch(fail)

  // Boxes what was missed, or gives the box there the class it should have.
  const agree = (finding: Finding) => {
    const { class_name, x, y, width, height } = finding
    const index = finding.kind === 'wrong_class' ? indexOver(finding, boxes) : -1
    if (index >= 0) withBox(index, (c, id) => c.setClass(id, class_name))
    else controls.current?.add({ class_name, x, y, width, height })
  }

  const dismiss = (finding: Finding) =>
    flush()
      .then(() => api.dismiss(projectId, position, finding.id))
      .then((now) => {
        if (shown.current === now.position) setFindings(now.findings)
        return api.project(projectId).then(setProject)
      })
      .catch(fail)

  const withBox = (index: number, action: (controls: Controls, id: string) => void) => {
    const id = controls.current?.idAt(index)
    if (controls.current && id) action(controls.current, id)
  }

  // From the panel. With ✋ on, the view goes to the box as well.
  const show = (index: number) =>
    withBox(index, (c, id) => {
      c.select(id)
      if (hand) c.centre(id)
    })

  const inMode = !!project && project.mode.kind !== 'all'
  const suggest = () =>
    api.addJob('suggest', { project_id: projectId, mode_only: inMode }).then(refresh, fail)

  // Saves first, as a mode can depend on what is boxed. False if it was refused.
  const enter = (mode: NewMode) =>
    flush()
      .then(() => api.setMode(projectId, mode))
      .then(async (now) => {
        setProject(now)
        setStatus('')
        const found = await api.around(projectId, position)
        setAround(found)
        if (found.place === null) go(found.next)
        return true
      })
      .catch((e: Error) => {
        fail(e)
        return false
      })

  const refreshFolder = () => {
    setStatus('Reading the folder…')
    api
      .refresh(projectId)
      .then(async (found) => {
        setProject(found.project)
        setStatus(
          `${found.added} new photos` +
            (found.missing > 0 ? `; ${found.missing} are no longer in the folder` : '') +
            (found.unreadable > 0 ? `; ${found.unreadable} label files could not be read` : ''),
        )
        setAround(await api.around(projectId, position))
      })
      .catch(fail)
  }

  function addClass(called?: string) {
    const name = called ?? prompt('New class name')?.trim()
    if (!name || !project) return
    void listen(api.setClasses(projectId, [...project.classes, name]))
  }

  // From now on `label` means this class, on every photo.
  function alias(label: string, name: string) {
    if (!project) return
    const hints = Object.fromEntries(
      project.classes.map((c) => {
        const hint = project.class_hints[c] ?? { prompt: '', thresholds: {}, aliases: [] }
        return [c, c === name ? { ...hint, aliases: [...(hint.aliases ?? []), label] } : hint]
      }),
    )
    void listen(api.setHints(projectId, hints))
  }

  return (
    <div className="flex h-full flex-col gap-2 p-3">
      <header className="flex flex-wrap items-center gap-2">
        <a className="underline" href="#/">
          Projects
        </a>
        <strong>{project?.name}</strong>
        <span className="text-stone-500 dark:text-stone-400">
          {project && whereabouts(project, around)}
        </span>
        <a className="underline" href={`#/models?project=${projectId}`}>
          Models
        </a>
        <button className={button} disabled={suggesting} onClick={suggest}>
          {suggesting ? 'Suggesting…' : inMode ? 'Suggest boxes in this mode' : 'Suggest boxes'}
        </button>
        {job && (
          <a
            className={`rounded px-2 text-sm ${!worker && active(job) ? 'bg-amber-100 dark:bg-amber-950' : 'bg-stone-200 dark:bg-stone-800'}`}
            href={`#/jobs/${job.id}`}
          >
            {job.kind}: {job.status}
            {job.status === 'running' && job.message && `, ${job.message}`}
            {job.status === 'running' && job.progress != null && ` (${Math.round(job.progress * 100)}%)`}
            {!worker && active(job) && ' (nothing to run it)'}
          </a>
        )}
        <span className="truncate text-stone-500 dark:text-stone-400">{image?.path}</span>
        {(draft || done) && (
          <span
            className={`rounded px-2 text-sm ${draft ? 'bg-amber-100 dark:bg-amber-950' : 'bg-green-100 dark:bg-green-950'}`}
          >
            {draft ? 'Draft' : 'Confirmed'}
          </span>
        )}
        {files && (
          <span
            className={`text-sm ${files.failed ? 'text-red-700 dark:text-red-400' : 'text-stone-500 dark:text-stone-400'}`}
          >
            {files.text}
          </span>
        )}
        <span className="ml-auto" role="status">
          {status}
        </span>
      </header>
      {project && <Modes project={project} onMode={enter} onRefresh={refreshFolder} />}
      {/* Classes and controls share a line when both fit; if not, the controls
          move to their own, together. */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {project?.classes.map((name, i) => (
            <button
              key={name}
              className={`${button} relative pt-2 ${i === current ? 'ring-2 ring-stone-800 dark:ring-stone-100' : ''}`}
              style={{ borderLeft: `6px solid ${colour(name)}` }}
              onClick={() => pick(i)}
            >
              {i < 9 && <kbd className="mr-1 text-stone-500 dark:text-stone-400">{i + 1}</kbd>}
              {name}
              <Progress boxes={project.class_boxes[name] ?? 0} className="absolute inset-x-1 top-0.5 h-1" />
            </button>
          ))}
          <button className={button} onClick={() => addClass()}>
            + class
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            className={button}
            disabled={!selected}
            onClick={() => selected && tighten(selected.id)}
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
                setAuto(e.target.checked)
                // Or the arrow keys and Space go to the checkbox.
                e.target.blur()
              }}
            />
            Tighten as I draw
          </label>
          <button className={button} disabled={!selected} onClick={erase}>
            Delete box
          </button>
          <button
            className={button}
            disabled={!loaded || boxes.length > 0 || done}
            onClick={() => finish([])}
          >
            No objects here
          </button>
          <button
            className={primary}
            disabled={!!notYet}
            title={notYet ?? 'The boxes are right and complete'}
            onClick={() => finish(boxes)}
          >
            <kbd className="mr-1 opacity-70">c</kbd>
            {done ? 'Confirmed' : warned && missing.length > 0 ? 'Confirm anyway' : 'Confirm'}
          </button>
          <button className={button} disabled={around?.previous == null} onClick={() => go(around?.previous)}>
            ← Previous
          </button>
          <button
            className={button}
            disabled={around?.next == null}
            onClick={() => go(around?.next)}
          >
            Next →
          </button>
          {project?.mode.kind === 'review' ? (
            <button className={button} onClick={nextUnsure}>
              Next to review
            </button>
          ) : (
            <button className={button} onClick={nextUnlabelled}>
              Next unlabelled
            </button>
          )}
        </div>
      </div>
      <p className="text-sm text-stone-500 dark:text-stone-400">
        {selected
          ? 'Box selected: drag its edges or corners to fit it, t tightens it, a class relabels it. Esc to draw more.'
          : 'Drag to draw a box. Pick the class first; click a box to change it. Wheel or the buttons zoom; to move, hold Space and drag, or turn on ✋ (m).'}
      </p>
      {suggested > 0 && (
        <div className="flex items-center gap-2 rounded bg-amber-100 px-3 py-1 dark:bg-amber-950">
          {suggested} suggested {suggested === 1 ? 'box' : 'boxes'}, dashed. Accept the right ones
          with ✓ and fix or delete the rest; the photo can't be confirmed until none are left.
          <button
            className={`${button} ml-auto`}
            onClick={() => controls.current?.accept(controls.current.suggestions())}
          >
            Accept all
          </button>
          <button
            className={button}
            onClick={() => controls.current?.suggestions().forEach((id) => controls.current?.remove(id))}
          >
            Discard all
          </button>
        </div>
      )}
      {warned && missing.length > 0 && (
        <div role="alert" className="rounded bg-amber-100 px-3 py-1 dark:bg-amber-950">
          The labels say <strong>{missing.join(', ')}</strong>, with no box. Draw it, say it is not
          there, or press the button (or c) again to confirm without: it stays under{' '}
          <em>Missing a label</em>.
        </div>
      )}
      <div className="flex min-h-0 grow gap-2">
        <div className="min-w-0 grow bg-stone-800 dark:bg-black">
          {image?.position === position && image.read_error && (
            <div role="alert" className="m-4 space-y-2 rounded bg-red-100 p-3 text-red-800 dark:bg-red-950 dark:text-red-200">
              <p>
                This photo is labelled, but its boxes are only in files and can't be read:{' '}
                {image.read_error}.
              </p>
              <p>Put the file back and try again, or give those boxes up and label it again.</p>
              <button className={button} onClick={() => setReload((n) => n + 1)}>
                Try again
              </button>{' '}
              <button
                className={button}
                onClick={() =>
                  window.confirm('Give up the boxes this photo had?') &&
                  api
                    .labelAgain(projectId, position)
                    .then(() => setReload((n) => n + 1))
                    .then(() => api.project(projectId).then(setProject))
                    .catch(fail)
                }
              >
                Label it again
              </button>
            </div>
          )}
          {project && image && loaded && (
            <Canvas
              key={position}
              image={image}
              url={api.imageUrl(projectId, image.position)}
              drawing={!panning && !hand}
              hand={hand}
              onHand={() => setHand((on) => !on)}
              enhanced={enhanced}
              onEnhance={() => setEnhanced((on) => !on)}
              classes={project.classes}
              known={known}
              findings={findings}
              currentClass={project.classes[current]}
              colour={colour}
              onChange={boxesChanged}
              onSelect={setSelected}
                  onDrawn={(id) => auto && tighten(id)}
              controls={(c) => (controls.current = c)}
            />
          )}
        </div>
        <div className="w-64 space-y-2 overflow-auto">
        {project && loaded && (
          <Clues
            clues={clues}
            boxes={boxes}
            absent={absent}
            classes={project.classes}
            colour={colour}
            onDraw={(name) => {
              controls.current?.deselect()
              setCurrent(project.classes.indexOf(name))
            }}
            onShow={(index) => show(index)}
            onAbsent={(name, gone) =>
              void say(gone ? [...absent, name] : absent.filter((n) => n !== name), added)
            }
            onAdd={(name) => void say(absent.filter((n) => n !== name), [...added, name])}
            onForget={(name) => void say(absent, added.filter((n) => n !== name))}
            onClass={addClass}
            onAlias={alias}
          />
        )}
        <ul className="space-y-1">
          {boxes.map((box, i) => {
            const about = sameAs(box, known)
            const score = about?.score
            const unsure =
              !box.suggested && score != null && score < REVIEW_BELOW && !about?.reviewed
            return (
            <li
              key={i}
              style={{
                borderLeft: `6px ${box.suggested ? 'dashed' : 'solid'} ${colour(box.class_name)}`,
              }}
              className={`flex items-center gap-1 bg-white px-2 dark:bg-stone-800 ${selected?.index === i ? 'ring-2 ring-inset ring-stone-800 dark:ring-stone-100' : ''}`}
            >
              {editing === i ? (
                <select
                  autoFocus
                  aria-label="Class of this box"
                  className="min-w-0 grow rounded border border-stone-300 bg-white dark:border-stone-600 dark:bg-stone-800"
                  value={box.class_name}
                  onChange={(e) => {
                    const name = e.target.value
                    withBox(i, (c, id) => c.setClass(id, name))
                    setEditing(undefined)
                  }}
                  onBlur={() => setEditing(undefined)}
                  onKeyDown={(e) => e.key === 'Escape' && setEditing(undefined)}
                >
                  {project?.classes.map((name) => <option key={name}>{name}</option>)}
                </select>
              ) : (
                <button
                  className="min-w-0 grow truncate py-1 text-left"
                  aria-pressed={selected?.index === i}
                  onClick={() => show(i)}
                >
                  {box.class_name}
                  {box.suggested && '?'}{' '}
                  <span className="text-xs text-stone-500 dark:text-stone-400">
                    {box.width}×{box.height}
                  </span>
                  {score != null && (
                    <span
                      className={`ml-1 text-xs ${unsure ? 'font-semibold text-red-700 dark:text-red-400' : 'text-stone-500 dark:text-stone-400'}`}
                      title="The model's confidence in this box"
                    >
                      {Math.round(score * 100)}%
                    </span>
                  )}
                  {box.suggested && about?.from_label && (
                    <span
                      className="ml-1 text-xs text-amber-700 dark:text-amber-400"
                      title="Less sure than usual: suggested because the photo's labels name it"
                    >
                      from label
                    </span>
                  )}
                </button>
              )}
              {box.suggested && (
                <button
                  className={icon}
                  title="Accept suggestion"
                  aria-label={`Accept box ${i + 1}`}
                  onClick={() => withBox(i, (c, id) => c.accept([id]))}
                >
                  ✓
                </button>
              )}
              {unsure && (
                <button
                  className={icon}
                  title="Looks right"
                  aria-label={`Box ${i + 1} looks right`}
                  onClick={() => confirm(box)}
                >
                  ✓
                </button>
              )}
              <button
                className={icon}
                title="Change class"
                aria-label={`Change the class of box ${i + 1}`}
                onClick={() => {
                  show(i)
                  setEditing(i)
                }}
              >
                ✎
              </button>
              <button
                className={icon}
                title="Delete box"
                aria-label={`Delete box ${i + 1}`}
                onClick={() => {
                  setEditing(undefined)
                  withBox(i, (c, id) => c.remove(id))
                }}
              >
                🗑
              </button>
            </li>
            )
          })}
          {findings.length > 0 && (
            <li className="pt-2 text-sm text-stone-500 dark:text-stone-400">
              A model disagrees (dotted):
            </li>
          )}
          {findings.map((finding) => (
            <li
              key={finding.id}
              style={{ borderLeft: `6px dotted ${colour(finding.class_name)}` }}
              className="flex items-center gap-1 bg-white px-2 dark:bg-stone-800"
            >
              <button
                className="min-w-0 grow truncate py-1 text-left"
                onClick={() => controls.current?.look(finding)}
              >
                {finding.kind === 'missing' ? 'no box: ' : 'rather: '}
                {finding.class_name}{' '}
                <span className="text-xs text-stone-500 dark:text-stone-400">
                  {Math.round(finding.score * 100)}%
                </span>
              </button>
              <button
                className={icon}
                title={finding.kind === 'missing' ? 'Add this box' : `Change the box to ${finding.class_name}`}
                aria-label={
                  finding.kind === 'missing'
                    ? `Add a box for the ${finding.class_name}`
                    : `Change the box to ${finding.class_name}`
                }
                onClick={() => agree(finding)}
              >
                ✓
              </button>
              <button
                className={icon}
                title="Dismiss: the labels are right"
                aria-label={`Dismiss the ${finding.class_name}`}
                onClick={() => dismiss(finding)}
              >
                ✕
              </button>
            </li>
          ))}
          {loaded && done && boxes.length === 0 && <li className="text-stone-500 dark:text-stone-400">No objects</li>}
        </ul>
        </div>
      </div>
    </div>
  )
}
