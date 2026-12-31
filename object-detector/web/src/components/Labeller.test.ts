// @vitest-environment jsdom
// What the labeller shows and asks of the server and the canvas.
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
    return createElement('canvas-stub')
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
    return createElement('clues-stub')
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
/** The server and canvas calls made since the last look. */
const calls = () => h.log.splice(0) as unknown[][]
const named = () => calls().map((c) => c[0])
const text = () => page.container.textContent!
const status = () => page.all('header [role=status]')[0]!.textContent
const texts = (selector: string) => page.all(selector).map((el) => el.textContent)
const button = (name: string) => page.find(name, 'button') as HTMLButtonElement
const confirmButton = () => page.all<HTMLButtonElement>('button[title]').find((b) => /^c(Confirm)/.test(b.textContent!))!
const badge = () => texts('header span.rounded')
/** What the canvas was last told to do. */
const canvas = () => {
  const { drawing, hand, enhanced, currentClass, url } = h.canvas
  return { drawing, hand, enhanced, currentClass, url }
}
const draw = (...boxes: object[]) => page.run(() => h.canvas.onChange(boxes))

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
  expect(calls()).toEqual(expect.arrayContaining([['project', 1], ['around', 1, 2], ['image', 1, 2]]))
  expect(text()).toContain('3 of 9')
  expect(text()).toContain('a/b.jpg')
  expect(canvas()).toEqual({ drawing: true, hand: false, enhanced: false, currentClass: 'cat', url: '/img/1/2' })
  expect([button('No objects here').disabled, confirmButton().disabled, confirmButton().title]).toEqual([
    false,
    true,
    'Draw a box, or use No objects here',
  ])
  expect(openDraft()).toBeUndefined()

  await draw(box('cat', 1))
  expect(openDraft()?.missing).toEqual([])
  expect(openDraft()?.whyNot).toBeUndefined()
  expect([status(), badge(), confirmButton().disabled]).toEqual(['Saving…', ['Draft'], false])
  expect(texts('li')[0]).toContain('cat 50×60')
  expect(calls()).toEqual([])
  await wait()
  expect(calls()).toEqual([['save', 1, 2, [box('cat', 1)], false], ['project', 1]])
  expect(status()).toBe('Saved')

  await draw(box('cat', 1))
  await wait()
  expect(calls()).toEqual([])

  await page.key('c')
  await wait()
  expect(calls()).toEqual([['save', 1, 2, [box('cat', 1)], true], ['project', 1], ['nextUnlabelled', 1, 2]])
  expect(badge()).toEqual(['Confirmed'])
  expect(confirmButton().textContent).toBe('cConfirmed')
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
  expect(badge()).toEqual(['Draft'])
  expect(text()).toContain('Files: waiting to be written')
  calls()
  await wait(3100)
  expect(calls()).toEqual([['image', 1, 2]])

  await page.click('Confirm')
  expect(page.all('[role=alert]')[0]!.textContent).toContain('The labels say dog, with no box.')
  expect(confirmButton().textContent).toBe('cConfirm anyway')
  expect(calls()).toEqual([])
  await page.click('Confirm anyway')
  await wait()
  expect(calls()).toEqual([['save', 1, 2, [box('cat', 1)], true], ['project', 1], ['nextUnlabelled', 1, 2]])
  expect(status()).toBe('Every photo here is labelled')

  h.answers.nextUnlabelled = { position: 2 }
  await page.click('Next unlabelled')
  expect(calls()).toEqual([['nextUnlabelled', 1, 2]])
  expect(status()).toBe('Only this photo is left to label')
  expect(location.hash).toBe('')
})

it('goes to the next of review and missing modes', async () => {
  h.project = project({ mode: { kind: 'review', labels: [], sources: [], words: '' } })
  h.image = image({ boxes: [box('cat', 1)] })
  h.answers.nextUnsure = { position: null }
  await open()
  calls()
  await page.click('Confirm')
  await wait()
  expect(named()).toEqual(['save', 'project', 'nextUnsure'])
  expect(status()).toBe('Nothing left to review')
  h.answers.nextUnsure = { position: 7 }
  await page.click('Next to review')
  expect(calls()).toEqual([['nextUnsure', 1, 2]])
  expect(location.hash).toBe('#/project/1/7')

  location.hash = ''
  h.project = project({ mode: { kind: 'missing', labels: [], sources: [], words: '' } })
  h.answers.around = { place: 9, previous: 1, next: null }
  await page.run(() => h.modes.onMode({ kind: 'missing' }))
  expect(calls()).toEqual([['setMode', 1, { kind: 'missing' }], ['around', 1, 2]])
  expect([location.hash, status(), button('Next →').disabled]).toEqual(['', '', true])
  await draw(box('dog', 2))
  await page.click('Confirm')
  await wait()
  expect(named()).toEqual(['save', 'project'])
  expect(status()).toBe('That was the last photo of this mode')

  h.answers.around = { place: null, previous: null, next: 5 }
  await page.run(() => h.modes.onMode({ kind: 'all' }))
  expect(location.hash).toBe('#/project/1/5')

  calls()
  h.fail.setMode = 'no'
  await page.run(async () => expect(await h.modes.onMode({ kind: 'label' })).toBe(false))
  expect(calls()).toEqual([['setMode', 1, { kind: 'label' }]])
  expect(status()).toBe('no')
})

it('answers the keyboard', async () => {
  h.image = image({ boxes: [box('cat', 1)] })
  await open()
  calls()
  const press = async (key: string) => {
    await page.key(key)
    return calls()
  }
  expect(await press(' ')).toEqual([])
  expect(canvas().drawing).toBe(false)
  await page.key(' ', document.body, 'keyup')
  expect(canvas().drawing).toBe(true)
  await press(' ')
  await page.run(() => window.dispatchEvent(new Event('blur')))
  expect(canvas().drawing).toBe(true)

  await press('m')
  expect([canvas().hand, canvas().drawing]).toEqual([true, false])
  await press('m')
  await press('e')
  expect(canvas().enhanced).toBe(true)
  await press('2')
  expect(canvas().currentClass).toBe('dog')
  await press('9')
  expect(canvas().currentClass).toBe('dog')
  expect(await press('Delete')).toEqual([])
  expect(await press('t')).toEqual([])
  expect(await press('Escape')).toEqual([['controls.deselect']])

  await page.run(() => h.canvas.onSelect({ id: 'id0', className: 'cat', index: 0 }))
  expect(text()).toContain('Box selected:')
  expect(texts('li button[aria-pressed=true]')[0]).toContain('cat')
  expect([button('Delete box').disabled, button('Tighten box').disabled]).toEqual([false, false])
  expect(await press('1')).toEqual([['controls.setClass', 'id0', 'cat']])
  expect(await press('Delete')).toEqual([['controls.remove', 'id0']])
  expect(await press('Backspace')).toEqual([['controls.remove', 'id0']])
  await page.key('t')
  await wait()
  expect(calls().slice(0, 2)).toEqual([
    ['controls.boxOf', 'id0'],
    ['tighten', 1, 2, { class_name: 'cat', x: 1, y: 2, width: 30, height: 40 }],
  ])

  for (const [key, to] of [['ArrowRight', 4], ['d', 4], ['ArrowLeft', 1], ['a', 1]] as const) {
    location.hash = ''
    await page.key(key)
    expect([key, location.hash]).toEqual([key, `#/project/1/${to}`])
  }
  location.hash = ''
  // A checkbox leaves the keys to the labeller.
  await page.key('d', page.all('input[type=checkbox]')[0]!)
  expect(location.hash).toBe('#/project/1/4')
})

it('tightens as drawn when asked, and says when it cannot', async () => {
  h.answers.tighten = { x: 5, y: 6, width: 7, height: 8 }
  await open()
  calls()
  await page.run(() => h.canvas.onDrawn('n1'))
  expect(calls()).toEqual([])
  await page.click(page.all('input[type=checkbox]')[0]!)
  await page.run(() => h.canvas.onDrawn('n1'))
  const drawn = { class_name: 'cat', x: 1, y: 2, width: 30, height: 40 }
  expect(calls()).toEqual([
    ['controls.boxOf', 'n1'],
    ['tighten', 1, 2, drawn],
    ['controls.boxOf', 'n1'],
    ['controls.replace', 'n1', { ...drawn, x: 5, y: 6, width: 7, height: 8 }],
  ])
  expect(status()).toBe('Tightening…')
  expect(localStorage.getItem('auto-tighten')).toBe('true')
  h.fail.tighten = 'no model'
  await page.run(() => h.canvas.onDrawn('n2'))
  expect(named()).toEqual(['controls.boxOf', 'tighten'])
  expect(status()).toBe('Not tightened: no model')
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
  const rows = () => page.all('li').map((li) => li.querySelector('button, select')?.textContent ?? li.textContent)
  expect(rows()).toEqual([
    'cat 50×6020%',
    'dog? 50×6090%from label',
    'A model disagrees (dotted):',
    'no box: dog 80%',
    'rather: dog 70%',
  ])
  expect(page.all('li')[0]!.style.borderLeft).toContain('solid')
  expect(page.all('li')[1]!.style.borderLeft).toContain('dashed')
  expect(text()).toContain('1 suggested box, dashed.')
  expect([confirmButton().disabled, confirmButton().title]).toEqual([true, 'Accept or delete the suggested boxes first'])
  calls()

  await page.click('Change the class of box 1')
  const list = page.all<HTMLSelectElement>('select[aria-label="Class of this box"]')[0]!
  expect([list.value, [...list.options].map((o) => o.value)]).toEqual(['cat', ['cat', 'dog']])
  await page.type(list, 'dog')
  expect(page.all('select[aria-label="Class of this box"]')).toHaveLength(0)
  expect(calls()).toEqual([['controls.idAt', 0], ['controls.select', 'id0'], ['controls.idAt', 0], ['controls.setClass', 'id0', 'dog']])

  await page.click('Accept box 2')
  await page.click('Delete box 2')
  expect(calls()).toEqual([['controls.idAt', 1], ['controls.accept', ['id1']], ['controls.idAt', 1], ['controls.remove', 'id1']])

  await page.click('Box 1 looks right')
  expect(calls()).toEqual([['reviewed', 1, 2, expect.objectContaining({ class_name: 'cat', x: 1 })], ['project', 1]])

  await page.key('m')
  await page.click('cat')
  expect(canvas().currentClass).toBe('cat')
  calls()
  await page.click(page.all('li button[aria-pressed]')[0]!)
  // With the hand on, the view goes to the box as well.
  expect(calls()).toEqual([['controls.idAt', 0], ['controls.select', 'id0'], ['controls.centre', 'id0']])

  await page.click('no box: ')
  await page.click('Add a box for the dog')
  await page.click('Change the box to dog')
  expect(calls()).toEqual([
    ['controls.look', expect.objectContaining({ id: 1 })],
    ['controls.add', { class_name: 'dog', x: 300, y: 10, width: 20, height: 20 }],
    ['controls.idAt', 0],
    ['controls.setClass', 'id0', 'dog'],
  ])

  await page.click('Accept all')
  await page.click('Discard all')
  expect(calls()).toEqual([
    ['controls.suggestions'],
    ['controls.accept', ['id1']],
    ['controls.suggestions'],
    ['controls.remove', 'id1'],
  ])

  await page.click('Dismiss the dog')
  expect(calls()).toEqual([['dismiss', 1, 2, 1], ['project', 1]])
  expect(text()).not.toContain('A model disagrees')
})

it('offers to try again when the boxes could not be read', async () => {
  h.image = image({ read_error: 'bad json' })
  vi.stubGlobal('confirm', () => true)
  await open()
  expect(page.all('[role=alert]')[0]!.textContent).toContain("can't be read: bad json.")
  expect(page.all('canvas-stub')).toHaveLength(0)
  expect([button('No objects here').disabled, confirmButton().title]).toEqual([true, 'Loading'])
  calls()
  await page.click('Try again')
  expect(named()).toEqual(['image'])
  await page.click('Label it again')
  expect(named()).toEqual(['labelAgain', 'project', 'image'])
})

it('hands on what the labels say of the whole photo', async () => {
  h.image = image({ context: ['meta:underwater'] })
  await open()
  expect(h.clues.context).toEqual(['meta:underwater'])
})

it('keeps classes, clues and the folder up to date', async () => {
  h.image = image({ clues: [{ class_name: 'dog', labels: ['puppy'], sources: ['added here'] }] })
  h.project = project({ class_hints: { cat: { prompt: 'p', thresholds: {}, aliases: ['kitty'] } } })
  h.answers.setClues = image({ absent: ['cat'] })
  h.answers.refresh = { project: h.project, added: 2, missing: 1, unreadable: 3 }
  vi.stubGlobal('prompt', () => ' fish ')
  await open()
  calls()
  await page.run(() => h.clues.onDraw('dog'))
  expect(calls()).toEqual([['controls.deselect']])
  expect(canvas().currentClass).toBe('dog')

  await page.run(() => h.clues.onShow(0))
  expect(calls()).toEqual([['controls.idAt', 0], ['controls.select', 'id0']])
  await page.run(() => h.clues.onAbsent('cat', true))
  expect(calls()).toEqual([['setClues', 1, 2, ['cat'], ['dog']], ['project', 1]])
  expect(h.clues.absent).toEqual(['cat'])

  await page.run(() => h.clues.onAbsent('cat', false))
  expect(calls()[0]).toEqual(['setClues', 1, 2, [], []])
  await page.run(() => h.clues.onAdd('cat'))
  expect(calls()[0]).toEqual(['setClues', 1, 2, [], ['cat']])
  await page.run(() => h.clues.onForget('dog'))
  expect(calls()[0]).toEqual(['setClues', 1, 2, ['cat'], []])

  const classes = () => calls().filter((c) => c[0] === 'setClasses' || c[0] === 'setHints')
  await page.run(() => h.clues.onClass())
  await page.run(() => h.clues.onClass('bird'))
  await page.click('+ class')
  await page.run(() => h.clues.onAlias('puppy', 'dog'))
  expect(classes()).toEqual([
    ['setClasses', 1, ['cat', 'dog', 'fish']],
    ['setClasses', 1, ['cat', 'dog', 'bird']],
    ['setClasses', 1, ['cat', 'dog', 'fish']],
    [
      'setHints',
      1,
      {
        cat: { prompt: 'p', thresholds: {}, aliases: ['kitty'] },
        dog: { prompt: '', thresholds: {}, aliases: ['puppy'] },
      },
    ],
  ])

  await page.run(() => h.modes.onRefresh())
  expect(named()).toEqual(['refresh', 'around'])
  expect(status()).toBe('2 new photos; 1 are no longer in the folder; 3 label files could not be read')
  h.fail.refresh = 'gone'
  await page.run(() => h.modes.onRefresh())
  expect(status()).toBe('gone')
})

it('shows the job and offers suggestions, and reads the photo again after a run', async () => {
  const job = (status: string, more: object = {}) => ({ id: 4, kind: 'suggest', status, params: {}, message: 'm', progress: 0.5, ...more })
  const link = () => page.all('a[href="#/jobs/4"]')[0]!.textContent
  const rerender = () => page.render(createElement(Labeller, { projectId: 1, position: 2 }))
  h.jobs = [job('running')]
  await open()
  expect(link()).toBe('suggest: running, m (50%)')
  expect(button('Suggesting…').disabled).toBe(true)
  h.jobs = [job('queued')]
  h.worker = false
  await rerender()
  expect(link()).toBe('suggest: queued (nothing to run it)')
  calls()
  h.jobs = [job('done')]
  await rerender()
  expect(link()).toBe('suggest: done')
  expect(calls()).toContainEqual(['image', 1, 2])

  await page.click('Suggest boxes')
  expect(calls()).toEqual([['addJob', 'suggest', { project_id: 1, mode_only: false }], ['refreshJobs']])
  h.project = project({ mode: { kind: 'label', labels: ['x'], sources: [], words: '' } })
  await page.run(() => h.modes.onMode({ kind: 'label' }))
  calls()
  await page.click('Suggest boxes in this mode')
  expect(calls()).toEqual([['addJob', 'suggest', { project_id: 1, mode_only: true }], ['refreshJobs']])
})

it('says when a save fails, and keeps it a draft', async () => {
  h.image = image({ boxes: [box('cat', 1)] })
  h.fail.save = 'disk'
  await open()
  calls()
  await page.click('Confirm')
  await wait()
  expect(named()).toEqual(['save'])
  expect([status(), badge(), confirmButton().textContent]).toEqual(['Not saved: disk', ['Draft'], 'cConfirm'])
  expect(button('No objects here').disabled).toBe(true)
})

it('confirms a photo with no objects', async () => {
  h.image = image({ clues: [{ class_name: 'dog', labels: ['puppy'], sources: ['tags'] }] })
  h.answers.nextUnlabelled = { position: 3 }
  await open()
  calls()
  await page.key('c')
  expect([calls(), status()]).toEqual([[], 'Draw a box, or use No objects here'])
  await page.click('No objects here')
  expect(page.all('[role=alert]')[0]!.textContent).toContain('dog')
  expect(calls()).toEqual([])
  await page.key('c')
  await wait()
  expect(calls()).toEqual([['save', 1, 2, [], true], ['project', 1], ['nextUnlabelled', 1, 2]])
  expect(location.hash).toBe('#/project/1/3')
  expect(texts('li')).toContain('No objects')
})

const at = (position: number) => createElement(Labeller, { projectId: 1, position })

it('saves what was drawn when moved to another photo', async () => {
  await open()
  calls()
  await draw(box('cat', 1))
  h.image = image({ position: 3, path: 'c/d.jpg', boxes: [box('dog', 100)], absent: ['cat'] })
  await page.render(at(3))
  expect(calls()).toEqual([['around', 1, 3], ['save', 1, 2, [box('cat', 1)], false], ['project', 1], ['image', 1, 3]])
  expect(canvas().url).toBe('/img/1/3')
  expect(text()).toContain('c/d.jpg')
  expect(texts('li')[0]).toContain('dog 50×60')
  await wait()
  expect(calls()).toEqual([])
  await draw(box('dog', 100), box('cat', 4))
  await wait()
  expect(calls()).toEqual([['save', 1, 3, [box('dog', 100), box('cat', 4)], false], ['project', 1]])
})

it('loads the next photo after a save in flight, and keeps its answer off it', async () => {
  await open()
  calls()
  h.hold = 'save'
  await draw(box('cat', 1))
  await wait()
  expect(h.held).toHaveLength(1)
  expect([named(), status()]).toEqual([['save'], 'Saving…'])
  h.image = image({ position: 3, path: 'c/d.jpg', boxes: [box('dog', 100)] })
  await page.render(at(3))
  await wait()
  expect(calls()).toEqual([['around', 1, 3]])
  expect(page.all('canvas-stub')).toHaveLength(0)
  h.hold = ''
  await page.run(() => h.held[0]!(image({ confirmed: true, revision: 3, boxes: [box('cat', 1)], absent: ['dog'] })))
  await wait()
  expect(calls()).toEqual([['project', 1], ['image', 1, 3]])
  expect(h.canvas.url).toBe('/img/1/3')
  expect(h.clues.absent).toEqual([])
  expect(h.clues.boxes).toMatchObject([box('dog', 100)])
  await draw(box('dog', 100), box('cat', 4))
  await wait()
  expect(calls()).toEqual([['save', 1, 3, [box('dog', 100), box('cat', 4)], false], ['project', 1]])
})
