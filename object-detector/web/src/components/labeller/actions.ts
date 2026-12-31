// What the labeller's buttons and keys do on the server and the canvas.
import type { Dispatch, RefObject, SetStateAction } from 'react'
import { api, type Around, type Clue, type Finding, type ImageRecord, type NewMode, type Project } from '../../api.ts'
import { indexOver, type Box } from '../../boxes.ts'
import { ADDED_HERE } from '../../clues.ts'
import type { Controls } from '../Canvas.tsx'

export interface Context {
  projectId: number
  position: number
  project: Project | undefined
  around: Around | undefined
  boxes: Box[]
  clues: Clue[]
  absent: string[]
  missing: string[]
  warned: boolean
  hand: boolean
  controls: RefObject<Controls | undefined>
  // The position on screen now, which a slow answer may no longer be for.
  shown: RefObject<number>
  flush: () => Promise<unknown>
  confirmBoxes: (now: Box[]) => Promise<boolean>
  heard: (from: ImageRecord) => void
  fail: (e: Error) => void
  refreshJobs: () => unknown
  readAgain: () => void
  setProject: Dispatch<SetStateAction<Project | undefined>>
  setAround: Dispatch<SetStateAction<Around | undefined>>
  setStatus: Dispatch<SetStateAction<string>>
  setWarned: Dispatch<SetStateAction<boolean>>
  setKnown: Dispatch<SetStateAction<Box[]>>
  setFindings: Dispatch<SetStateAction<Finding[]>>
}

export const inMode = (project: Project | undefined) => !!project && project.mode.kind !== 'all'

// Where to go.
function moving(c: Context) {
  const { projectId, position } = c
  const go = (to: number | null | undefined) => {
    if (to != null) location.hash = `#/project/${projectId}/${to}`
  }
  const nextUnlabelled = () =>
    c
      .flush()
      .then(() => api.nextUnlabelled(projectId, position))
      .then(({ position: next }) => {
        if (next === null) c.setStatus('Every photo here is labelled')
        else if (next === position) c.setStatus('Only this photo is left to label')
        else go(next)
      })
      .catch(c.fail)
  const nextUnsure = () =>
    c
      .flush()
      .then(() => api.nextUnsure(projectId, position))
      .then(({ position: next }) => (next === null ? c.setStatus('Nothing left to review') : go(next)))
      .catch(c.fail)
  // Saves first, as a mode can depend on what is boxed. False if it was refused.
  const enter = (mode: NewMode) =>
    c
      .flush()
      .then(() => api.setMode(projectId, mode))
      .then(async (now) => {
        c.setProject(now)
        c.setStatus('')
        const found = await api.around(projectId, position)
        c.setAround(found)
        if (found.place === null) go(found.next)
        return true
      })
      .catch((e: Error) => {
        c.fail(e)
        return false
      })

  // Then on to the next photo with something to do.
  const onward = () => {
    if (c.project?.mode.kind === 'review') return nextUnsure()
    if (c.project?.mode.kind !== 'missing') return nextUnlabelled()
    // Some of these are labelled already, and are here for the label.
    if (c.around?.next == null) c.setStatus('That was the last photo of this mode')
    else go(c.around.next)
  }
  const finish = (now: Box[]) => {
    if (c.missing.length > 0 && !c.warned) {
      c.setWarned(true)
      return
    }
    void c.confirmBoxes(now).then((ok) => {
      if (!ok) return
      return onward()
    })
  }

  return { go, nextUnlabelled, nextUnsure, enter, finish }
}

// What a person knows beside the boxes, and the classes.
function telling(c: Context) {
  const { projectId, position, project, absent } = c
  const added = c.clues.flatMap((clue) =>
    clue.class_name && clue.sources.includes(ADDED_HERE) ? [clue.class_name] : [],
  )
  // Kept at once: it isn't part of the draft.
  const say = (nowAbsent: string[], nowAdded: string[]) => {
    c.setWarned(false)
    return c
      .flush()
      .then(() => api.setClues(projectId, position, nowAbsent, nowAdded))
      .then((now) => {
        if (c.shown.current === now.position) c.heard(now)
        return api.project(projectId).then(c.setProject)
      })
      .catch(c.fail)
  }
  const without = (list: string[], name: string) => list.filter((n) => n !== name)
  const setAbsent = (name: string, gone: boolean) =>
    void say(gone ? [...absent, name] : without(absent, name), added)
  const addClue = (name: string) => void say(without(absent, name), [...added, name])
  const forget = (name: string) => void say(absent, without(added, name))

  // After a change to the classes: what the labels say depends on them.
  const listen = (changed: Promise<Project>) =>
    changed
      .then((now) => {
        c.setProject(now)
        return api.image(projectId, position)
      })
      .then((now) => c.shown.current === now.position && c.heard(now))
      .catch(c.fail)
  function addClass(called?: string) {
    const name = called ?? prompt('New class name')?.trim()
    if (!name || !project) return
    void listen(api.setClasses(projectId, [...project.classes, name]))
  }
  // From now on `label` means this class, on every photo.
  function alias(label: string, name: string) {
    if (!project) return
    const hints = Object.fromEntries(
      project.classes.map((cls) => {
        const hint = project.class_hints[cls] ?? { prompt: '', thresholds: {}, aliases: [] }
        return [cls, cls === name ? { ...hint, aliases: [...(hint.aliases ?? []), label] } : hint]
      }),
    )
    void listen(api.setHints(projectId, hints))
  }

  return { setAbsent, addClue, forget, addClass, alias }
}

// The boxes listed beside the photo, and what a model says about them.
function reviewing(c: Context) {
  const { projectId, position, controls } = c
  // Do something to the box listed at `index`.
  const withBox = (index: number, action: (controls: Controls, id: string) => void) => {
    const id = controls.current?.idAt(index)
    if (controls.current && id) action(controls.current, id)
  }
  // From the panel. With ✋ on, the view goes to the box as well.
  const show = (index: number) =>
    withBox(index, (ctl, id) => {
      ctl.select(id)
      if (c.hand) ctl.centre(id)
    })
  const confirm = (box: Box) =>
    c
      .flush()
      .then(() => api.reviewed(projectId, position, box))
      .then((found) => {
        c.setKnown(found.boxes)
        return api.project(projectId).then(c.setProject)
      })
      .catch(c.fail)
  // Boxes what was missed, or gives the box there the class it should have.
  const agree = (finding: Finding) => {
    const { class_name, x, y, width, height } = finding
    const index = finding.kind === 'wrong_class' ? indexOver(finding, c.boxes) : -1
    if (index >= 0) withBox(index, (ctl, id) => ctl.setClass(id, class_name))
    else controls.current?.add({ class_name, x, y, width, height })
  }
  const dismiss = (finding: Finding) =>
    c
      .flush()
      .then(() => api.dismiss(projectId, position, finding.id))
      .then((now) => {
        if (c.shown.current === now.position) c.setFindings(now.findings)
        return api.project(projectId).then(c.setProject)
      })
      .catch(c.fail)

  return { withBox, show, confirm, agree, dismiss }
}

// The project as a whole: the worker, the folder and a photo labelled afresh.
function running(c: Context) {
  const { projectId, position } = c
  const suggest = () =>
    api.addJob('suggest', { project_id: projectId, mode_only: inMode(c.project) }).then(c.refreshJobs, c.fail)
  const refreshFolder = () => {
    c.setStatus('Reading the folder…')
    api
      .refresh(projectId)
      .then(async (found) => {
        c.setProject(found.project)
        c.setStatus(
          `${found.added} new photos` +
            (found.missing > 0 ? `; ${found.missing} are no longer in the folder` : '') +
            (found.unreadable > 0 ? `; ${found.unreadable} label files could not be read` : ''),
        )
        c.setAround(await api.around(projectId, position))
      })
      .catch(c.fail)
  }
  const labelAgain = () =>
    window.confirm('Give up the boxes this photo had?') &&
    api
      .labelAgain(projectId, position)
      .then(() => c.readAgain())
      .then(() => api.project(projectId).then(c.setProject))
      .catch(c.fail)

  return { suggest, refreshFolder, labelAgain }
}

export const actionsFor = (c: Context) => ({ ...moving(c), ...telling(c), ...reviewing(c), ...running(c) })

export type Actions = ReturnType<typeof actionsFor>
