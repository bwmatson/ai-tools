// @vitest-environment jsdom
// Characterization: what the labeller shows and asks of the server and the canvas.
import { createElement, useEffect } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { mount } from '../testing/dom.ts'
import { openDraft } from '../drafts.ts'
import { Labeller } from './Labeller.tsx'

const h = vi.hoisted(() => ({
  log: [] as unknown[],
  image: {} as Record<string, unknown>,
  project: {} as Record<string, unknown>,
  jobs: [] as unknown[],
  worker: true,
  canvas: undefined as any,
  modes: undefined as any,
  clues: undefined as any,
  fail: {} as Record<string, string>,
  answers: {} as Record<string, unknown>,
  // The name of a call to leave unanswered, and the way to answer each one later.
  hold: '',
  held: [] as ((answer: unknown) => void)[],
}))

vi.mock('../api.ts', () => ({
  api: new Proxy(
    {},
    {
      get: (_, name: string) => (...args: unknown[]) => {
        if (name === 'imageUrl') return `/img/${args[0]}/${args[1]}`
        h.log.push([name, ...args])
        if (h.fail[name]) return Promise.reject(new Error(h.fail[name]))
        if (h.hold === name) return new Promise((resolve) => h.held.push(resolve))
        const answer = h.answers[name]
        return Promise.resolve(structuredClone(answer ?? (name === 'image' || name === 'save' ? h.image : h.project)))
      },
    },
  ),
}))
vi.mock('../jobs.ts', () => ({
  active: (j: { status: string }) => j.status === 'queued' || j.status === 'running',
  useJobs: () => ({ jobs: h.jobs, worker: h.worker, refresh: () => h.log.push(['refreshJobs']) }),
}))
const controls = new Proxy(
  {},
  {
    get: (_, name: string) => (...args: unknown[]) => {
      h.log.push([`controls.${name}`, ...args])
      if (name === 'idAt') return `id${String(args[0])}`
      if (name === 'boxOf') return { class_name: 'cat', x: 1, y: 2, width: 30, height: 40 }
      if (name === 'suggestions') return ['id1']
      return undefined
    },
  },
)
vi.mock('./Canvas.tsx', () => ({
  Canvas: (props: any) => {
    h.canvas = props
    useEffect(() => {
      props.controls(controls)
    })
    const { drawing, hand, enhanced, currentClass, url } = props
    return createElement('canvas-stub', { 'data-p': JSON.stringify({ drawing, hand, enhanced, currentClass, url }) })
  },
}))
vi.mock('./Modes.tsx', () => ({
  Modes: (props: any) => {
    h.modes = props
    return createElement('modes-stub')
  },
}))
vi.mock('./Clues.tsx', () => ({
  Clues: (props: any) => {
    h.clues = props
    return createElement('clues-stub', { 'data-p': JSON.stringify([props.boxes.length, props.absent, props.clues.length]) })
  },
}))

const box = (class_name: string, x: number, more: object = {}) => ({ class_name, x, y: 10, width: 50, height: 60, ...more })
const image = (more: object = {}) => ({
  position: 2,
  path: 'a/b.jpg',
  width: 640,
  height: 480,
  done: false,
  draft: false,
  confirmed: false,
  revision: 0,
  written: 0,
  write_error: null,
  read_error: null,
  labels: {},
  clues: [],
  absent: [],
  boxes: [],
  findings: [],
  ...more,
})
const project = (more: object = {}) => ({
  id: 1,
  name: 'Pets',
  classes: ['cat', 'dog'],
  class_boxes: { cat: 3 },
  class_hints: {},
  images: 9,
  done: 1,
  drafts: 0,
  saving: { to: { db: false, coco: true, yolo: false }, place: null },
  mode: { kind: 'all', labels: [], sources: [], words: '' },
  mode_images: 9,
  mode_done: 1,
  ...more,
})

let page: Awaited<ReturnType<typeof mount>>
const open = async () => {
  page = await mount(createElement(Labeller, { projectId: 1, position: 2 }))
  return page
}
const wait = (ms = 400) => page.run(() => vi.advanceTimersByTimeAsync(ms))
const step = async (title: string) => {
  page.shot(title)
  expect({ calls: h.log.splice(0), hash: location.hash }).toMatchSnapshot(title)
}
const done = () => expect(page.steps.join('\n')).toMatchSnapshot('markup')

beforeEach(() => {
  vi.useFakeTimers()
  Object.assign(h, { log: [], image: image(), project: project(), jobs: [], worker: true, fail: {}, hold: '', held: [], answers: { around: { place: 3, previous: 1, next: 4 } } })
  location.hash = ''
  localStorage.clear()
})
afterEach(async () => {
  await page.unmount()
  document.body.innerHTML = ''
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('draws boxes, saves them, and confirms with the c key', async () => {
  await open()
  await step('loaded')
  await page.run(() => h.canvas.onChange([box('cat', 1)]))
  expect(openDraft()?.missing).toEqual([])
  expect(openDraft()?.whyNot).toBeUndefined()
  await step('drawn')
  await wait()
  await step('saved')
  await page.run(() => h.canvas.onChange([box('cat', 1)]))
  await wait()
  await step('unchanged boxes are not saved')
  await page.key('c')
  await wait()
  await step('confirmed and on to the next')
  done()
})

it('warns about a label with no box before confirming, then goes on', async () => {
  h.image = image({
    done: false,
    confirmed: true,
    revision: 2,
    written: 1,
    boxes: [box('cat', 1)],
    clues: [
      { class_name: 'dog', labels: ['puppy'], sources: ['tags'] },
      { class_name: 'cat', labels: ['cat'], sources: ['added here'] },
    ],
  })
  h.answers.nextUnlabelled = { position: null }
  await open()
  await step('loaded draft, files waiting')
  await wait(3100)
  await step('looked for the files again')
  await page.click('Confirm')
  await step('warned')
  await page.click('Confirm anyway')
  await wait()
  await step('confirmed')
  h.answers.nextUnlabelled = { position: 2 }
  await page.click('Next unlabelled')
  await step('only this one left')
  done()
})

it('goes to the next of review and missing modes', async () => {
  h.project = project({ mode: { kind: 'review', labels: [], sources: [], words: '' } })
  h.image = image({ boxes: [box('cat', 1)] })
  h.answers.nextUnsure = { position: null }
  await open()
  await page.click('Confirm')
  await wait()
  await step('review: nothing left')
  h.answers.nextUnsure = { position: 7 }
  await page.click('Next to review')
  await step('review: next')
  h.project = project({ mode: { kind: 'missing', labels: [], sources: [], words: '' } })
  h.answers.around = { place: 9, previous: 1, next: null }
  await page.run(() => h.modes.onMode({ kind: 'missing' }))
  await step('entered missing')
  await page.run(() => h.canvas.onChange([box('dog', 2)]))
  await page.click('Confirm')
  await wait()
  await step('missing: last photo')
  h.answers.around = { place: null, previous: null, next: 5 }
  await page.run(() => h.modes.onMode({ kind: 'all' }))
  await step('not in the mode')
  h.fail.setMode = 'no'
  await page.run(async () => expect(await h.modes.onMode({ kind: 'label' })).toBe(false))
  await step('refused')
  done()
})

it('answers the keyboard', async () => {
  h.image = image({ boxes: [box('cat', 1)] })
  await open()
  await step('loaded')
  for (const key of [' ', 'm', 'e', '2', '9', 'Delete', 't', 'Escape']) {
    await page.key(key)
    await step(`key ${key}`)
  }
  await page.key(' ', document.body, 'keyup')
  await step('space up')
  await page.run(() => h.canvas.onSelect({ id: 'id0', className: 'cat', index: 0 }))
  await step('selected')
  for (const key of ['1', 'Delete', 'Backspace', 't']) {
    await page.key(key)
    await wait()
    await step(`selected, key ${key}`)
  }
  for (const key of ['ArrowRight', 'd', 'ArrowLeft', 'a']) {
    location.hash = ''
    await page.key(key)
    await step(`key ${key}`)
  }
  location.hash = ''
  await page.key('d', page.all('input[type=checkbox]')[0]!)
  await step('from the checkbox')
  await page.run(() => window.dispatchEvent(new Event('blur')))
  await step('blur')
  done()
})

it('tightens as drawn when asked, and says when it cannot', async () => {
  h.answers.tighten = { x: 5, y: 6, width: 7, height: 8 }
  await open()
  await page.run(() => h.canvas.onDrawn('n1'))
  await step('off')
  await page.click(page.all('input[type=checkbox]')[0]!)
  await page.run(() => h.canvas.onDrawn('n1'))
  await step('on')
  expect(localStorage.getItem('auto-tighten')).toBe('true')
  h.fail.tighten = 'no model'
  await page.run(() => h.canvas.onDrawn('n2'))
  await step('failed')
  done()
})

it('lists boxes and findings and acts on them', async () => {
  h.image = image({
    boxes: [box('cat', 1, { score: 0.2 }), box('dog', 100, { suggested: true, score: 0.9, from_label: true })],
    findings: [
      { id: 1, kind: 'missing', class_name: 'dog', x: 300, y: 10, width: 20, height: 20, score: 0.8 },
      { id: 2, kind: 'wrong_class', class_name: 'dog', x: 1, y: 10, width: 50, height: 60, score: 0.7 },
    ],
  })
  h.answers.reviewed = h.image
  h.answers.dismiss = { ...h.image, findings: [] }
  await open()
  await step('loaded')
  await page.click('Change the class of box 1')
  await step('editing')
  await page.type(page.all('select')[0]!, 'dog')
  await step('class changed')
  await page.click('Accept box 2')
  await page.click('Delete box 2')
  await step('accept and delete')
  await page.click('Box 1 looks right')
  await step('looks right')
  await page.key('m')
  await page.click('cat', )
  await step('class button')
  await page.click(page.all('li button[aria-pressed]')[0]!)
  await step('show with the hand on')
  await page.click('no box: ')
  await page.click('Add a box for the dog')
  await page.click('Change the box to dog')
  await step('findings agreed')
  await page.click('Accept all')
  await page.click('Discard all')
  await step('suggestions')
  await page.click('Dismiss the dog')
  await step('dismissed')
  done()
})

it('offers to try again when the boxes could not be read', async () => {
  h.image = image({ read_error: 'bad json' })
  vi.stubGlobal('confirm', () => true)
  await open()
  await step('unreadable')
  await page.click('Try again')
  await step('again')
  await page.click('Label it again')
  await step('label again')
  done()
})

it('keeps classes, clues and the folder up to date', async () => {
  h.image = image({ clues: [{ class_name: 'dog', labels: ['puppy'], sources: ['added here'] }] })
  h.project = project({ class_hints: { cat: { prompt: 'p', thresholds: {}, aliases: ['kitty'] } } })
  h.answers.setClues = image({ absent: ['cat'] })
  h.answers.refresh = { project: h.project, added: 2, missing: 1, unreadable: 3 }
  vi.stubGlobal('prompt', () => ' fish ')
  await open()
  await page.run(() => h.clues.onDraw('dog'))
  await step('draw dog')
  await page.run(() => h.clues.onShow(0))
  await page.run(() => h.clues.onAbsent('cat', true))
  await step('absent')
  await page.run(() => h.clues.onAbsent('cat', false))
  await page.run(() => h.clues.onAdd('cat'))
  await page.run(() => h.clues.onForget('dog'))
  await step('said')
  await page.run(() => h.clues.onClass())
  await page.run(() => h.clues.onClass('bird'))
  await page.click('+ class')
  await page.run(() => h.clues.onAlias('puppy', 'dog'))
  await step('classes')
  await page.run(() => h.modes.onRefresh())
  await step('refreshed')
  h.fail.refresh = 'gone'
  await page.run(() => h.modes.onRefresh())
  await step('refresh failed')
  done()
})

it('shows the job and offers suggestions, and reads the photo again after a run', async () => {
  const job = (status: string, more: object = {}) => ({ id: 4, kind: 'suggest', status, params: {}, message: 'm', progress: 0.5, ...more })
  h.jobs = [job('running')]
  await open()
  await step('running')
  h.jobs = [job('queued')]
  h.worker = false
  await page.render(createElement(Labeller, { projectId: 1, position: 2 }))
  await step('queued, no worker')
  h.jobs = [job('done')]
  await page.render(createElement(Labeller, { projectId: 1, position: 2 }))
  await step('done: read again')
  await page.click('Suggest boxes')
  await step('asked')
  h.project = project({ mode: { kind: 'label', labels: ['x'], sources: [], words: '' } })
  await page.run(() => h.modes.onMode({ kind: 'label' }))
  await page.click('Suggest boxes in this mode')
  await step('asked in the mode')
  done()
})

it('says when a save fails, and keeps it a draft', async () => {
  h.image = image({ boxes: [box('cat', 1)] })
  h.fail.save = 'disk'
  await open()
  await page.click('Confirm')
  await wait()
  await step('not saved')
  await page.click('No objects here')
  await step('no objects is disabled')
  done()
})

it('confirms a photo with no objects', async () => {
  h.image = image({ clues: [{ class_name: 'dog', labels: ['puppy'], sources: ['tags'] }] })
  h.answers.nextUnlabelled = { position: 3 }
  await open()
  await page.key('c')
  await step('c does nothing on an empty photo')
  await page.click('No objects here')
  await step('warned')
  await page.key('c')
  await wait()
  await step('c after the warning')
  done()
})

const at = (position: number) => createElement(Labeller, { projectId: 1, position })

it('saves what was drawn when moved to another photo', async () => {
  await open()
  await step('loaded')
  await page.run(() => h.canvas.onChange([box('cat', 1)]))
  h.image = image({ position: 3, path: 'c/d.jpg', boxes: [box('dog', 100)], absent: ['cat'] })
  await page.render(at(3))
  await step('moved before the save was due')
  await wait()
  await step('settled')
  await page.run(() => h.canvas.onChange([box('dog', 100), box('cat', 4)]))
  await wait()
  await step('saved on the second photo')
  done()
})

it('loads the next photo after a save in flight, and keeps its answer off it', async () => {
  await open()
  h.hold = 'save'
  await page.run(() => h.canvas.onChange([box('cat', 1)]))
  await wait()
  expect(h.held).toHaveLength(1)
  await step('save in flight')
  h.image = image({ position: 3, path: 'c/d.jpg', boxes: [box('dog', 100)] })
  await page.render(at(3))
  await wait()
  await step('moved while saving')
  h.hold = ''
  await page.run(() => h.held[0]!(image({ confirmed: true, revision: 3, boxes: [box('cat', 1)], absent: ['dog'] })))
  await wait()
  await step('late answer')
  expect(h.canvas.url).toBe('/img/1/3')
  expect(h.clues.absent).toEqual([])
  expect(h.clues.boxes).toMatchObject([box('dog', 100)])
  await page.run(() => h.canvas.onChange([box('dog', 100), box('cat', 4)]))
  await wait()
  await step('saved on the second photo')
  done()
})
