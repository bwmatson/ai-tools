// @vitest-environment jsdom
// The box toolbar, the class list input, the sync report and a job's bar.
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
  const toolbar = () => page.all('[role=toolbar]')[0]
  const at = () => toolbar() && [toolbar()!.style.top, toolbar()!.style.right]
  const labels = () => page.all('button').map((b) => b.getAttribute('aria-label'))
  const select = () => page.all<HTMLSelectElement>('select')[0]
  const change = () => page.click('Change the class of the selected box')

  expect(toolbar()!.textContent).toContain('cat? 40%')
  expect(at()).toEqual(['60px', '650px'])
  expect(labels()).toEqual(['Accept the selected box', 'Change the class of the selected box', 'Delete the selected box'])
  expect(h.log.splice(0)).toEqual([['add', 'update-viewport'], ['add', 'animation'], ['add', 'resize'], 'observe'])
  await page.click('Accept the selected box')
  await change()
  expect([select()!.getAttribute('aria-label'), select()!.value]).toEqual(['Class of the selected box', 'cat'])
  expect([...select()!.options].map((o) => o.value)).toEqual(['cat', 'dog'])
  expect(toolbar()!.textContent).not.toContain('40%')
  await page.key('Escape', select()!)
  expect(select()).toBeUndefined()
  await change()
  await page.type(select()!, 'dog')
  expect(select()).toBeUndefined()
  await page.click('Delete the selected box')
  expect(h.log.splice(0)).toEqual([['accept', ['a']], ['setClass', 'a', 'dog'], ['remove', 'a']])

  const moved = async (to: { x: number; y: number }) => {
    Object.assign(rect, to)
    await page.render(bar())
    return at()
  }
  bodies.pop()
  // Under the box when there is no room over it.
  expect(await moved({ x: 780, y: 5 })).toEqual(['55px', '0px'])
  expect(toolbar()!.textContent).not.toContain('?')
  expect(labels()).not.toContain('Accept the selected box')
  expect(await moved({ x: 5, y: 580 })).toEqual(['540px', '650px'])
  for (const out of [{ x: -200, y: 100 }, { x: 900, y: 100 }, { x: 100, y: -200 }, { x: 100, y: 700 }]) {
    expect(await moved(out)).toBeUndefined()
  }
  items = 0
  expect(await moved({ x: 100, y: 100 })).toBeUndefined()
  items = 1
  h.selected = []
  await page.render(bar())
  expect(toolbar()).toBeUndefined()
  h.selected = [{ annotation: { id: 'gone' } }]
  await page.render(bar())
  expect(toolbar()).toBeUndefined()
  expect(h.log).toEqual([])
  await page.unmount()
  expect(h.log.splice(0)).toEqual([['remove', 'update-viewport'], ['remove', 'animation'], ['remove', 'resize'], 'unobserve'])
  h.annotator = undefined
  h.selected = []
  page = await mount(bar())
  expect(page.container.innerHTML).toBe('')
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
      onEnter: () => log.push('enter'),
    })
  }
  page = await mount(createElement(Held))
  const input = page.all<HTMLInputElement>('input')[0]!
  const offered = () => page.all('[role=option] span:first-child').map((el) => el.textContent)
  const marked = () => page.all('[aria-selected=true] span:first-child')[0]?.textContent
  const press = (key: string) => page.key(key, input)

  expect([input.getAttribute('aria-label'), input.placeholder, input.getAttribute('aria-expanded')]).toEqual(['L', 'p', 'false'])
  await page.run(() => input.focus())
  expect(offered()).toEqual(['cat', 'cow', 'dog'])
  expect(page.all('[role=option]')[0]!.textContent).toBe('cat1 photos')
  expect(input.getAttribute('aria-expanded')).toBe('true')
  const marks: unknown[] = [marked()]
  for (const key of ['ArrowDown', 'ArrowDown', 'ArrowDown', 'ArrowUp', 'x']) {
    await press(key)
    marks.push(marked())
  }
  expect(marks).toEqual(['cat', 'cow', 'dog', 'cat', 'dog', 'dog'])
  await press('Tab')
  expect([input.value, log.length]).toEqual(['', 0])
  await page.type(input, 'c')
  expect(offered()).toEqual(['cat', 'cow'])
  await press('Tab')
  expect(input.value).toBe('cat')
  await page.type(input, 'cat, d')
  await press('Enter')
  expect(input.value).toBe('cat, dog')
  await page.type(input, 'zz')
  await press('ArrowDown')
  expect(offered()).toEqual([])
  log.length = 0
  await press('Enter')
  expect(log).toEqual(['enter'])
  await page.type(input, 'c')
  await page.fire(page.all('li')[1]!, new MouseEvent('mouseover', { bubbles: true }))
  expect(marked()).toBe('cow')
  const down = new MouseEvent('mousedown', { bubbles: true, cancelable: true })
  await page.fire(page.all('li')[1]!, down)
  expect([down.defaultPrevented, input.value]).toEqual([true, 'cow'])
  await page.type(input, 'd')
  expect(offered()).toEqual(['dog'])
  await press('Escape')
  expect(offered()).toEqual([])
  await page.type(input, 'c')
  await page.run(() => input.blur())
  expect(offered()).toEqual([])
})

it('Synced says what was read and what is left', async () => {
  const project = (db: boolean, in_files: number, count = 3) => ({ id: 2, done: count, in_files, saving: { to: { db } } }) as any
  const saved = (n: number, classes: string[] = []) => ({
    created: n,
    updated: 0,
    classes,
    unread: Array.from({ length: n }, (_, i) => ({ position: i, path: `p${i}`, error: 'bad' })),
  }) as any
  let again = 0
  const view = (p: any, s: any) => createElement(Synced, { project: p, saved: s, onAgain: () => again++ })
  const paragraphs = () => page.all('p').map((el) => el.textContent)
  const items = () => page.all('li').map((el) => el.textContent)
  page = await mount(view(project(false, 2), undefined))
  expect(paragraphs()).toEqual(['2 of 3 labelled photos are only in files so far.'])
  await page.render(view(project(false, 0, 0), saved(0)))
  expect(page.container.textContent).toBe('')
  await page.render(view(project(true, 0), saved(1)))
  expect(paragraphs()).toEqual(['Read from the files: 1 photos added to the database, 0 updated.'])
  expect(page.all('[role=alert]')).toHaveLength(0)
  await page.render(view(project(true, 2), undefined))
  expect(paragraphs()).toEqual(["2 labelled photos couldn't be read from their files, and are still only there."])
  expect(page.all('[role=alert]')).toHaveLength(1)
  await page.render(view(project(true, 22), saved(22, ['a', 'b'])))
  expect(paragraphs()).toContain('Add these classes first: a, b.')
  expect(items()).toHaveLength(21)
  expect([items()[0], items().at(-1)]).toEqual(['p0: bad', 'and 2 more'])
  expect(page.all('li a')[1]!.getAttribute('href')).toBe('#/project/2/1')
  await page.click('Try again')
  expect(again).toBe(1)
})

it('JobProgress shows each state', async () => {
  const view = (status: string, progress: number | null) =>
    createElement(JobProgress, { job: { id: 1, status, progress } as any })
  page = await mount(view('done', null))
  const shown = async (status: string, progress: number | null) => {
    await page.render(view(status, progress))
    const bar = page.all('[role=progressbar]')[0]
    if (!bar) return null
    const fill = bar.firstElementChild as HTMLElement
    return [page.container.textContent, bar.getAttribute('aria-valuenow'), fill.style.width, fill.classList.contains('animate-pulse')]
  }

  expect(await shown('done', 1)).toBeNull()
  expect(await shown('queued', null)).toEqual(['waiting', null, '0px', false])
  expect(await shown('queued', 0.5)).toEqual(['waiting', null, '0px', false])
  expect(await shown('running', null)).toEqual(['working', null, '100%', true])
  expect(await shown('running', 0)).toEqual(['0%', '0', '0%', false])
  expect(await shown('running', 0.333)).toEqual(['33%', '33', '33.3%', false])
  expect(page.all('[role=progressbar]')[0]!.getAttribute('aria-label')).toBe('Job 1')
})
