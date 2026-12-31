// @vitest-environment jsdom
// Characterization of the box toolbar, the class list input, the sync report and a job's bar.
import { createElement, useState } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { mount } from '../testing/dom.ts'
import { BoxBar } from './BoxBar.tsx'
import { ClassInput } from './ClassInput.tsx'
import { JobProgress } from './JobProgress.tsx'
import { Synced } from './Synced.tsx'

const h = vi.hoisted(() => ({ annotator: undefined as any, selected: [] as any[], log: [] as unknown[] }))
vi.mock('@annotorious/react', () => ({
  useAnnotator: () => h.annotator,
  useSelection: () => ({ selected: h.selected }),
}))
vi.mock('openseadragon', () => ({
  default: {
    Point: class {
      x: number
      y: number
      constructor(x: number, y: number) {
        this.x = x
        this.y = y
      }
    },
  },
}))

let page: Awaited<ReturnType<typeof mount>>
afterEach(async () => {
  await page.unmount()
  document.body.innerHTML = ''
})
const done = () => expect(page.steps.join('\n')).toMatchSnapshot('markup')

it('BoxBar follows the selected box', async () => {
  const rect = { x: 100, y: 100, w: 50, h: 40 }
  const bodies = [{ purpose: 'tagging', value: 'cat' }, { purpose: 'suggested' }]
  const note = (what: string) => (name: string) => h.log.push([what, name])
  const viewport = { imageToViewerElementCoordinates: (p: { x: number; y: number }) => p, getContainerSize: () => ({ x: 800, y: 600 }) }
  let items = 1
  h.annotator = {
    viewer: { addHandler: note('add'), removeHandler: note('remove'), world: { getItemCount: () => items }, viewport },
    state: { store: { observe: () => h.log.push('observe'), unobserve: () => h.log.push('unobserve') } },
    getAnnotations: () => [{ id: 'a', bodies, target: { selector: { geometry: rect } } }],
  }
  h.selected = [{ annotation: { id: 'a' } }]
  const controls = {
    current: new Proxy({}, { get: (_, name: string) => (...args: unknown[]) => h.log.push([name, ...args]) }) as any,
  }
  const bar = () => createElement(BoxBar, { classes: ['cat', 'dog'], controls, scoreOf: () => ' 40%' })
  page = await mount(bar())
  page.shot('suggested')
  await page.click('Accept the selected box')
  await page.click('Change the class of the selected box')
  page.shot('editing')
  await page.key('Escape', page.all('select')[0]!)
  page.shot('escaped')
  await page.click('Change the class of the selected box')
  await page.type(page.all('select')[0]!, 'dog')
  page.shot('changed')
  await page.click('Delete the selected box')
  bodies.pop()
  Object.assign(rect, { x: 780, y: 5 })
  await page.render(bar())
  page.shot('plain, near the top right')
  Object.assign(rect, { x: 5, y: 580 })
  await page.render(bar())
  page.shot('near the bottom left')
  for (const at of [{ x: -200, y: 100 }, { x: 900, y: 100 }, { x: 100, y: -200 }, { x: 100, y: 700 }]) {
    Object.assign(rect, at)
    await page.render(bar())
    page.shot(`out of sight ${at.x},${at.y}`)
  }
  Object.assign(rect, { x: 100, y: 100 })
  items = 0
  await page.render(bar())
  page.shot('no photo')
  items = 1
  h.selected = []
  await page.render(bar())
  page.shot('nothing selected')
  h.selected = [{ annotation: { id: 'gone' } }]
  await page.render(bar())
  page.shot('gone')
  await page.unmount()
  expect(h.log).toMatchSnapshot('calls')
  h.annotator = undefined
  h.selected = []
  page = await mount(bar())
  page.shot('no annotator')
  done()
})

it('ClassInput offers, completes and submits', async () => {
  const log: unknown[] = []
  function Held() {
    const [value, setValue] = useState('')
    return createElement(ClassInput, {
      label: 'L',
      value,
      known: [['cat', 1], ['cow', 2], ['dog', 3]],
      placeholder: 'p',
      onChange: (v: string) => {
        log.push(['change', v])
        setValue(v)
      },
      onEnter: () => log.push(['enter']),
    })
  }
  page = await mount(createElement(Held))
  const input = page.all<HTMLInputElement>('input')[0]!
  const stable = (title: string) => {
    page.shot(title)
    log.push([title])
  }
  stable('closed')
  await page.run(() => input.focus())
  stable('open')
  for (const key of ['ArrowDown', 'ArrowDown', 'ArrowDown', 'ArrowDown', 'ArrowUp', 'ArrowUp', 'x']) {
    await page.key(key, input)
    stable(key)
  }
  await page.key('Tab', input)
  stable('Tab with nothing typed')
  await page.type(input, 'c')
  stable('typed')
  await page.key('Tab', input)
  stable('Tab completes')
  await page.type(input, 'cat, d')
  await page.key('Enter', input)
  stable('Enter completes')
  await page.type(input, 'zz')
  await page.key('ArrowDown', input)
  await page.key('Enter', input)
  stable('Enter submits')
  await page.type(input, 'c')
  await page.fire(page.all('li')[1]!, new MouseEvent('mouseover', { bubbles: true }))
  stable('hovered')
  await page.fire(page.all('li')[1]!, new MouseEvent('mousedown', { bubbles: true, cancelable: true }))
  stable('pressed')
  await page.type(input, 'd')
  await page.key('Escape', input)
  stable('escaped')
  await page.run(() => input.blur())
  stable('blurred')
  expect(log).toMatchSnapshot('calls')
  done()
})

it('Synced says what was read and what is left', async () => {
  const project = (db: boolean, in_files: number, count = 3) => ({ id: 2, done: count, in_files, saving: { to: { db } } }) as any
  const saved = (n: number, classes: string[] = []) => ({
    created: n,
    updated: 0,
    classes,
    unread: Array.from({ length: n }, (_, i) => ({ position: i, path: `p${i}`, error: 'bad' })),
  }) as any
  const cases: [any, any][] = [
    [project(false, 2), undefined],
    [project(false, 0, 0), saved(0)],
    [project(true, 0), saved(1)],
    [project(true, 2), undefined],
    [project(true, 22), saved(22, ['a', 'b'])],
  ]
  const view = ([p, s]: [any, any]) => createElement(Synced, { project: p, saved: s, onAgain: () => {} })
  page = await mount(view(cases[0]!))
  for (const [i, c] of cases.entries()) {
    await page.render(view(c))
    page.shot(`case ${i}`)
  }
  done()
})

it('JobProgress shows each state', async () => {
  const view = (status: string, progress: number | null) =>
    createElement(JobProgress, { job: { id: 1, status, progress } as any })
  page = await mount(view('done', null))
  for (const [status, progress] of [['done', 1], ['queued', null], ['queued', 0.5], ['running', null], ['running', 0], ['running', 0.333]] as const) {
    await page.render(view(status, progress))
    page.shot(`${status} ${progress}`)
  }
  done()
})
