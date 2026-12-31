// @vitest-environment jsdom
// The Jobs, job, Projects and Models screens and the folder search.
import { createElement } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '../testing/dom.ts'
import { RequestError } from '../api.ts'
import { Home } from './Home.tsx'
import { JobDetail, Jobs } from './Jobs.tsx'
import { ProjectModel } from './ProjectModel.tsx'
import { Similar } from './Similar.tsx'

const h = vi.hoisted(() => ({
  log: [] as unknown[],
  answers: {} as Record<string, unknown>,
  fail: {} as Record<string, unknown>,
  jobs: [] as unknown[],
  worker: true,
  suggest: undefined as any,
}))

vi.mock('../api.ts', async (original) => ({
  ...(await original<object>()),
  api: new Proxy(
    {},
    {
      get: (_, name: string) => (...args: unknown[]) => {
        if (name === 'thumbnail') return `/t?${String(args[0])}`
        if (name === 'datasetUrl') return `/d/${String(args[0])}/${String(args[1])}`
        h.log.push([name, ...args])
        if (h.fail[name]) return Promise.reject(h.fail[name])
        return Promise.resolve(structuredClone(h.answers[name]))
      },
    },
  ),
}))
vi.mock('../jobs.ts', () => ({
  active: (j: { status: string }) => j.status === 'queued' || j.status === 'running',
  useJobs: () => ({ jobs: h.jobs, worker: h.worker, refresh: () => h.log.push(['refreshJobs']) }),
}))
vi.mock('./Suggest.tsx', () => ({
  Suggest: (props: any) => {
    h.suggest = props
    return createElement('suggest-stub', { 'data-p': String(props.jobs.length) })
  },
}))

let page: Awaited<ReturnType<typeof mount>>
const calls = () => h.log.splice(0)
const texts = (selector: string) => page.all(selector).map((el) => el.textContent)
const text = () => page.container.textContent!
const button = (name: string) => page.find(name, 'button') as HTMLButtonElement
const wait = (ms: number) => page.run(() => vi.advanceTimersByTimeAsync(ms))
const job = (id: number, more: object = {}) => ({
  id,
  kind: 'train',
  status: 'done',
  params: { project_id: 1 },
  message: 'ok',
  result: null,
  created_at: '2026-01-02T03:04:05Z',
  not_before: null,
  progress: null,
  history: [],
  ...more,
})

beforeEach(() => {
  vi.useFakeTimers()
  // Dates read the same on any machine.
  for (const method of ['toLocaleString', 'toLocaleTimeString'] as const)
    vi.spyOn(Date.prototype, method).mockImplementation(function (this: Date) {
      return `${method}(${this.toISOString()})`
    })
  Object.assign(h, { log: [], answers: {}, fail: {}, jobs: [], worker: true })
  location.hash = ''
})
afterEach(async () => {
  await page.unmount()
  document.body.innerHTML = ''
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Jobs', () => {
  const jobs = [
    job(1, { status: 'running', progress: 0.4 }),
    job(2, { kind: 'tune', params: { project_id: 2 } }),
    job(3, { kind: 'suggest', status: 'failed', params: {} }),
  ]
  const sections = () =>
    page.all('section').map((section) => [
      section.querySelector('h2')!.textContent,
      [...section.querySelectorAll('li a')].map((a) => a.textContent),
      section.querySelector('p')?.textContent,
    ])

  it('lists them, filtered and polled', async () => {
    h.answers = { jobs, projects: [{ id: 1, name: 'Pets' }] }
    page = await mount(createElement(Jobs, { projectId: undefined }))
    expect(calls()).toEqual([['jobs'], ['projects']])
    expect(sections()).toEqual([
      ['Active', ['#1 train'], undefined],
      ['Finished', ['#2 tune', '#3 suggest'], undefined],
    ])
    const row = texts('li')[0]!
    expect(row).toContain('Pets')
    expect(row).toContain('toLocaleString(2026-01-02T03:04:05.000Z)')
    expect(row).toContain('running: ok')
    expect(texts('button')).toEqual(['Stop'])
    const [type, project] = page.all<HTMLSelectElement>('select')
    expect([...type!.options].map((o) => o.value)).toEqual(['', 'suggest', 'train', 'tune', 'promote', 'prioritise', 'similar'])
    expect([...project!.options].map((o) => o.textContent)).toEqual(['All projects', 'Pets'])

    await page.type(type!, 'tune')
    expect(location.hash).toBe('#/jobs?kind=tune')
    await page.render(createElement(Jobs, { projectId: 1, kind: 'train' }))
    expect([type!.value, project!.value]).toEqual(['train', '1'])
    expect(sections()).toEqual([
      ['Active', ['#1 train'], undefined],
      ['Finished', [], 'None yet.'],
    ])
    expect(calls()).toEqual([])
    await page.render(createElement(Jobs, { projectId: undefined, kind: 'tune' }))
    expect(texts('li a')).toEqual(['#2 tune'])
    await page.render(createElement(Jobs, { projectId: 1, kind: 'train' }))

    h.fail.jobs = new Error('down')
    await wait(2000)
    expect(calls()).toEqual([['jobs']])
    expect(text()).toContain('down')
    expect(texts('li a')).toEqual(['#1 train'])

    await page.render(createElement(Jobs, { projectId: 9 }))
    expect(sections()).toEqual([
      ['Active', [], 'Nothing running or waiting.'],
      ['Finished', [], 'None yet.'],
    ])
  })

  it('shows nothing before the first answer', async () => {
    h.fail = { jobs: new Error('down'), projects: new Error('down') }
    page = await mount(createElement(Jobs, { projectId: undefined }))
    expect(texts('main > p')).toEqual(['down'])
    expect(page.all('section')).toHaveLength(0)
  })
})

describe('JobDetail', () => {
  const show = async (more: object) => {
    h.answers = { job: job(4, more), projects: [{ id: 1, name: 'Pets' }] }
    page = await mount(createElement(JobDetail, { jobId: 4 }))
    expect(calls()).toEqual([['job', 4], ['projects']])
  }
  const headings = () => texts('h2')
  /** The name and value pairs of the section under this heading. */
  const values = (title: string) => {
    const section = page.all('section').find((el) => el.querySelector('h2')?.textContent === title)!
    const names = [...section.querySelectorAll('dt')]
    return names.map((dt) => [dt.textContent, dt.nextElementSibling!.textContent])
  }
  const usedColumn = () => texts('th').includes('Used')

  it('shows a queued training waiting to try again', async () => {
    await show({ status: 'queued', not_before: '2026-01-02T05:00:00Z', params: { project_id: 1, settings: { epochs: 3 } } })

    expect(headings()).toEqual(['train: queued', 'Progress so far', 'Settings', 'Hyperparameters'])
    expect(text()).toContain('ok (tries again at toLocaleTimeString(2026-01-02T05:00:00.000Z))')
    expect(text()).toContain('queued toLocaleString(2026-01-02T03:04:05.000Z)')
    expect(text()).toContain('Nothing yet.')
    expect(values('Settings')).toEqual([['project_id', '1']])
    expect(usedColumn()).toBe(true)
    expect(button('Stop').disabled).toBe(false)
    expect(page.all('[role=progressbar]')).toHaveLength(1)
    expect(page.find('Pets', 'a').getAttribute('href')).toBe('#/models?project=1')
  })

  it('shows a finished training: result, evaluation and history, latest first', async () => {
    await show({
      result: { version: 7, evaluation: { new: { map50: 0.5, map50_95: 0.3, classes: {} } }, settings: { lr0: 0.1 }, extra: { a: 1 } },
      history: [
        { at: '2026-01-02T03:05:00Z', message: 'one', progress: 0.5 },
        { at: '2026-01-02T03:06:00Z', message: 'two', progress: null },
      ],
    })

    expect(headings()).toEqual(['train: done', 'Result', 'On the test photos', 'Progress so far', 'Settings', 'Hyperparameters'])
    expect(values('Result')).toEqual([['version', '7'], ['extra', '{"a":1}']])
    expect(texts('ol li')).toEqual(['toLocaleTimeString(2026-01-02T03:06:00.000Z)two', 'toLocaleTimeString(2026-01-02T03:05:00.000Z)one50%'])
    expect(usedColumn()).toBe(true)
    expect(texts('button')).toEqual([])
  })

  it('explains what tuning changes, for a failed one', async () => {
    await show({ kind: 'tune', status: 'failed', params: { project_id: 5, steps: 2 } })

    expect(headings()).toEqual(['tune: failed', 'Progress so far', 'Settings', 'Hyperparameters'])
    expect(page.find('project 5', 'a').getAttribute('href')).toBe('#/models?project=5')
    expect(page.find('ok', 'p').className).toContain('text-red-700')
    expect(text()).toContain('is the number of trials')
    expect(text()).toContain('These are what the tuning changes.')
    expect(usedColumn()).toBe(false)
  })

  it('tables the trials of a tuning', async () => {
    await show({ kind: 'tune', result: { trials: [{ settings: { lr0: 0.01 }, score: 0.4, seconds: 90 }], settings: { lr0: 0.01 } } })

    expect(headings()).toEqual(['tune: done', 'Result', 'Trials', 'Progress so far', 'Settings', 'Hyperparameters'])
    expect(texts('tbody tr th')[0]).toBe('1 (best)')
    expect(texts('tbody tr td').slice(0, 2)).toEqual(['0.400', '1.5'])
    expect(text()).not.toContain('These are what the tuning changes.')
  })

  it('points a trial at the Models page', async () => {
    await show({ kind: 'suggest', result: { trial: [1], model: 'x' } })

    expect(headings()).toEqual(['suggest: done', 'Result', 'Progress so far', 'Settings'])
    expect(values('Result')).toEqual([['model', 'x']])
    expect(page.find('Models page', 'a').getAttribute('href')).toBe('#/models?project=1')
  })

  it('has no such link for a trial without a project', async () => {
    await show({ kind: 'suggest', params: {}, result: { trial: [1] } })

    expect(text()).not.toContain('A trial:')
    expect(text()).not.toContain('queued toLocaleString')
  })

  it('says when it cannot be read', async () => {
    h.fail = { job: new Error('gone') }
    h.answers = { projects: [] }
    page = await mount(createElement(JobDetail, { jobId: 4 }))
    expect(texts('main > p')).toEqual(['Projects / Jobs / #4', 'gone'])
    expect(page.all('section')).toHaveLength(0)
  })
})

describe('Similar', () => {
  const found = {
    examples: ['a.jpg'],
    images: [
      { path: 'a.jpg', score: 1, probability: 0.9, by_words: 0, by_examples: 0 },
      { path: 'c.jpg', score: 0.5, probability: 0.00005, by_words: 1, by_examples: 2 },
      { path: 'b.jpg', score: 0.4, probability: 0.02, by_words: 2, by_examples: 1 },
    ],
  }
  const combobox = (i: number) => page.all('input[role=combobox]')[i]!
  const photo = (path: string) => page.all(`button[title="${path}"]`)[0]!
  /** Each photo shown: its path, whether it is chosen, and its note. */
  const grid = () => page.all('button[title]').map((b) => [b.title, b.getAttribute('aria-pressed') === 'true', b.textContent])
  const statuses = () => texts('[role=status]')

  it('asks for a folder first', async () => {
    page = await mount(createElement(Similar, { folder: '', onChosen: () => {} }))
    expect(text()).toBe('Choose a folder first.')
  })

  it('offers examples, searches, and narrows the results', async () => {
    const chosen: [string[], string][] = []
    const onChosen = (paths: string[], words: string) => {
      chosen.push([paths, words])
    }
    h.answers = {
      folderClasses: [['cat', 3]],
      folderImages: ['a.jpg', 'b.jpg'],
      addJob: job(8, { kind: 'similar', status: 'queued', params: { text: 'fish' }, message: '' }),
      job: job(8, { kind: 'similar', params: { text: 'fish' }, result: found }),
    }
    page = await mount(createElement(Similar, { folder: 'f', onChosen }))
    expect(calls()).toEqual([['folderClasses', 'f']])
    expect(button('Search').disabled).toBe(true)

    await page.type(combobox(1), 'cat, dog')
    await page.click('Show examples to pick from')
    expect(calls()).toEqual([['folderImages', 'f', ['cat', 'dog']]])
    expect(grid()).toEqual([['a.jpg', false, ''], ['b.jpg', false, '']])

    await page.click(photo('a.jpg'))
    await page.click(photo('b.jpg'))
    await page.click(photo('b.jpg'))
    expect(grid()).toEqual([['a.jpg', true, ''], ['b.jpg', false, '']])
    expect(text()).toContain('(1 picked), then Search.')
    expect(text()).toContain('1 examples picked.')
    expect(button('Search').disabled).toBe(false)

    await page.type(combobox(0), ' fish ')
    await page.click('Search')
    expect(calls()).toEqual([['addJob', 'similar', { folder: 'f', limit: 2000, text: 'fish', examples: ['a.jpg'], classes: ['cat', 'dog'] }]])
    expect(statuses()).toEqual(['queued: waiting for the worker'])
    expect(button('Search').disabled).toBe(true)
    expect(button('Stop')).toBeDefined()
    expect(grid()).toEqual([])

    await wait(2000)
    expect(calls()).toEqual([['job', 8]])
    expect(statuses()).toEqual([])
    expect(grid()).toEqual([['a.jpg', true, 'example'], ['c.jpg', true, '<0.1%'], ['b.jpg', true, '2.0%']])
    expect(text()).toContain('3 images chosen, 1 of them your examples.')
    expect(chosen.at(-1)).toEqual([['a.jpg', 'c.jpg', 'b.jpg'], 'fish'])

    await page.click(photo('b.jpg'))
    expect(grid()[2]).toEqual(['b.jpg', false, '2.0%'])
    expect(chosen.at(-1)).toEqual([['a.jpg', 'c.jpg'], 'fish'])

    const [combine, sort] = page.all<HTMLSelectElement>('select')
    await page.type(combine!, 'both')
    await page.type(sort!, 'file name')
    expect(grid().map((g) => g[0])).toEqual(['a.jpg', 'b.jpg', 'c.jpg'])

    await page.type(page.all('input[type=range]')[0]!, '90')
    expect(text()).toContain('Drop matches under40%')
    expect(grid().map((g) => g[0])).toEqual(['a.jpg'])
    expect(text()).toContain('No match is over the threshold.')

    await page.type(page.all('input[type=range]')[0]!, '0')
    expect(text()).toContain('Drop matches underoff')
    const most = page.all<HTMLInputElement>('input[type=number]')[0]!
    await page.type(combine!, 'either')
    await page.type(most, '2')
    expect(grid().map((g) => g[0])).toEqual(['a.jpg', 'c.jpg'])
    await page.type(most, '')
    expect(most.value).toBe('1')
    expect(grid().map((g) => g[0])).toEqual(['a.jpg'])

    await page.click('Clear them')
    expect(text()).not.toContain('examples picked')
    expect(calls()).toEqual([])
  })

  it('says when no photo has the class, and when things fail', async () => {
    h.answers = { folderClasses: [], folderImages: [] }
    page = await mount(createElement(Similar, { folder: 'f', onChosen: () => {} }))
    await page.type(combobox(1), 'cat, dog')
    await page.click('Show examples to pick from')
    expect(statuses()).toEqual(['No photos here have cat or dog. A class is found once a box of it has been drawn or accepted.'])

    h.fail = { folderImages: new Error('no folder'), addJob: new Error('no job') }
    await page.click('Show examples to pick from')
    expect(text()).toContain('no folder')
    expect(statuses()).toEqual([])
    calls()
    await page.type(combobox(0), 'x')
    await page.key('Enter', combobox(0))
    expect(calls()).toEqual([['addJob', 'similar', expect.objectContaining({ text: 'x', examples: [] })]])
    expect(text()).toContain('no job')
    expect(text()).not.toContain('no folder')
  })

  const search = async (images: object[]) => {
    h.answers = { folderClasses: [], addJob: job(8, { kind: 'similar', result: { images } }) }
    page = await mount(createElement(Similar, { folder: 'f', onChosen: () => {} }))
    await page.type(combobox(0), 'x')
    await page.click('Search')
  }

  it('shows results with one ranking and no probabilities', async () => {
    await search([{ path: 'z.jpg', score: 1 }])

    expect(grid()).toEqual([['z.jpg', true, '']])
    expect(text()).toContain('1 images chosen.')
    expect(page.all('select')).toHaveLength(1)
    expect(page.all('input[type=range]')).toHaveLength(0)
  })

  it('says when no match is over the threshold', async () => {
    await search([{ path: 'z.jpg', score: 1, probability: 0.001 }])
    await page.type(page.all('input[type=range]')[0]!, '100')

    expect(text()).toContain('No match is over the threshold.')
    expect(text()).toContain('0 images chosen.')
    expect(grid()).toEqual([])
  })
})

describe('Home', () => {
  const projects = [{ id: 3, name: 'Pets', done: 1, images: 4, drafts: 2 }]
  const input = (i: number) => page.all<HTMLInputElement>('input:not([type=checkbox])')[i]!
  const boxes = () => page.all<HTMLInputElement>('input[type=checkbox]').map((el) => el.checked)

  it('browses folders, reads labels and makes a project', async () => {
    h.answers = {
      projects,
      folders: { path: '', folders: ['c'], images: 2 },
      labels: { images: 2, with_labels: 1, unreadable: 0, sources: ['tags'], labels: [['cat', 1], ['dog', 2]] },
      place: { base: 'c', photos: 'c' },
      create: { id: 9 },
    }
    const asked: string[] = []
    vi.stubGlobal('confirm', (message: string) => asked.push(message) > 0)
    page = await mount(createElement(Home))
    expect(calls()).toEqual([['projects'], ['folders', '']])
    expect(texts('li')[0]).toContain('Pets1 of 4 labelled, 2 in draft')
    expect(page.find('COCO', 'a').getAttribute('href')).toBe('/d/3/coco')
    expect(button('Choose classes from the labels in this folder').disabled).toBe(true)
    expect(button('Start labelling').disabled).toBe(true)

    await page.click('Delete')
    expect(asked).toEqual(['Delete "Pets" and its boxes? Photos and saved files are kept.'])
    expect(calls()).toEqual([['remove', 3], ['projects']])

    await page.click('📁 c')
    expect(calls()).toEqual([['folders', 'c']])
    expect(text()).toContain('(2 images here)')
    await page.click('📁 c')
    expect(calls()).toEqual([['folders', 'c/c']])
    await page.click('c')
    expect(calls()).toEqual([['folders', 'c']])

    await page.click('Choose classes from the labels in this folder')
    expect(calls()).toEqual([['labels', 'c', []], ['place', 'c']])
    expect(text()).toContain('1 of 2 images have labels.')
    expect(text()).toContain('c/annotations/confirmed.json')

    await page.click('cat (1)')
    await page.click('dog (2)')
    expect(input(2).value).toBe('cat, dog')
    expect(button('cat (1)').getAttribute('aria-pressed')).toBe('true')
    await page.click(page.all('input[type=checkbox]')[0]!)
    expect(calls()).toEqual([['labels', 'c', ['tags']]])
    // The source, then COCO, YOLO and the database.
    expect(boxes()).toEqual([true, true, true, false])

    await page.click('Start labelling')
    expect(calls()).toEqual([['create', { name: 'c', folder: 'c', classes: ['cat', 'dog'], save_to: { db: false, coco: true, yolo: true }, categories: {} }]])
    expect(location.hash).toBe('#/project/9/0')

    await page.type(input(1), 'My pets')
    await page.type(input(2), ' a, ,b ')
    h.fail.create = new RequestError('taken', 3)
    await page.click('Start labelling')
    expect(calls()).toEqual([['create', expect.objectContaining({ name: 'My pets', classes: ['a', 'b'] })]])
    expect(page.find('taken', 'p').textContent).toBe('taken. Open that project')
    expect(page.find('Open that project', 'a').getAttribute('href')).toBe('#/project/3/0')
    expect(button('Start labelling').disabled).toBe(false)

    await page.click('drives')
    // The labels are asked for once more before the reading is called off.
    expect(calls()).toEqual([['folders', ''], ['labels', '', ['tags']]])
    expect(text()).not.toContain('taken')
    expect(button('Start labelling').disabled).toBe(true)
  })

  it('shows errors', async () => {
    h.answers = { projects: [] }
    h.fail = { folders: new Error('no drives') }
    page = await mount(createElement(Home))
    expect(text()).toContain('no drives')
    expect(text()).toContain('None yet.')
  })

  it('shows label and place errors', async () => {
    h.answers = { projects: [], folders: { path: '', folders: ['c'], images: 0 } }
    h.fail = { labels: new Error('bad labels'), place: new Error('bad place') }
    page = await mount(createElement(Home))
    await page.click('📁 c')
    await page.click('Choose classes from the labels in this folder')
    expect(page.find('bad', 'p').textContent).toMatch(/bad (labels|place)/)
    expect(text()).not.toContain('Reading label files')
  })
})

describe('ProjectModel', () => {
  const project = (more: object = {}) => ({
    id: 1,
    name: 'Pets',
    done: 2,
    images: 5,
    classes: ['cat', 'dog'],
    class_boxes: { cat: 60 },
    prioritised: 0,
    saving: { to: { db: true, coco: false, yolo: false }, place: null },
    in_files: 0,
    ...more,
  })
  const jobs = [
    job(1, { result: { version: '3', champion: 2, valid_map50_95: 0.123456, note: 'x', images: {} } }),
    job(2, { kind: 'suggest', result: { trial: [], model: 'm' } }),
    job(3, { kind: 'prioritise', status: 'running' }),
  ]

  it('says what each category of label does, and changes it', async () => {
    h.answers = {
      project: project({ categories: { junk: 'ignore' } }),
      projectLabels: { uses: { junk: 'ignore', meta: 'context' } },
      setCategories: project({ categories: { junk: 'ignore', meta: 'box' } }),
    }
    page = await mount(createElement(ProjectModel, { projectId: 1 }))
    const meta = () => page.all<HTMLSelectElement>('select').find((el) => el.parentElement!.textContent!.startsWith('meta'))!
    expect(meta().value).toBe('context')
    calls()
    await page.type(meta(), 'box')
    expect(calls()).toEqual([['setCategories', 1, { junk: 'ignore', meta: 'box' }]])
    expect(meta().value).toBe('box')
  })

  it('loads with nothing yet, and reports failure', async () => {
    h.fail = { project: new Error('no project') }
    h.worker = false
    page = await mount(createElement(ProjectModel, { projectId: 1 }))
    expect(calls()).toEqual([['project', 1]])
    expect(text()).toContain('no project')
    expect(page.all('[role=alert]')[0]!.textContent).toContain('Nothing is watching for jobs')
    expect(text()).toContain('None yet.')
    expect(headings()).toEqual(['Jobs all jobs', 'Labelled boxes', 'What to label next', 'Train', 'Tune with AIDE'])
  })

  const headings = () => texts('h2')

  it('starts each kind of job, and changes where boxes are saved', async () => {
    h.jobs = jobs
    h.answers = {
      project: project(),
      addJob: job(9),
      saveTo: { project: project({ prioritised: 4 }), created: 1, updated: 2, unread: [], classes: [] },
      folderOrder: project(),
    }
    page = await mount(createElement(ProjectModel, { projectId: 1 }))
    expect(calls()).toEqual([['project', 1], ['projectLabels', 1, []]])
    expect(headings()).toContain('Where boxes are saved')
    expect(text()).toContain('2 of 5 labelled')
    expect(page.all('[role=alert]')).toHaveLength(0)
    expect(text()).toContain('version: 3 · champion: 2 · valid_map50_95: 0.123')
    expect(text()).toContain('trial: m')
    expect(texts('ul li').filter((t) => /^(cat|dog)/.test(t!))).toEqual([
      'cat60 · enough to start, 140 more for good results',
      'dog0 · 50 more to reach the minimum',
    ])
    expect(page.all('suggest-stub')[0]!.getAttribute('data-p')).toBe('3')
    expect(button('Choose what to label next').disabled).toBe(true)
    expect(text()).not.toContain('photos in order')

    await page.click('Make champion')
    expect(calls()).toEqual([['addJob', 'promote', { project_id: 1, version: '3' }], ['refreshJobs']])

    const [variant, backend] = page.all<HTMLSelectElement>('select')
    const [epochs, trials] = page.all<HTMLInputElement>('input[type=number]')
    expect([variant!.value, epochs!.value, backend!.value, trials!.value]).toEqual(['medium', '30', 'claude', '4'])
    await page.type(variant!, 'nano')
    await page.type(epochs!, '7')
    await page.click('Train')
    await page.type(backend!, 'modal')
    await page.type(trials!, '2')
    await page.click('Tune')
    expect(calls()).toEqual([
      ['addJob', 'train', { project_id: 1, settings: { variant: 'nano', epochs: 7 } }],
      ['refreshJobs'],
      ['addJob', 'tune', { project_id: 1, backend: 'modal', steps: 2 }],
      ['refreshJobs'],
    ])

    // COCO, YOLO, then the database.
    await page.click(page.all('input[type=checkbox]')[1]!)
    expect(calls()).toEqual([['saveTo', 1, { db: true, coco: false, yolo: true }]])
    expect(text()).toContain('Read from the files: 1 photos added to the database, 2 updated.')
    expect(text()).toContain('4 photos in order')
    await page.click('Back to folder order')
    expect(calls()).toEqual([['folderOrder', 1]])
    expect(text()).not.toContain('photos in order')

    h.jobs = []
    await page.render(createElement(ProjectModel, { projectId: 1 }))
    calls()
    await page.click('Choose what to label next')
    expect(calls()).toEqual([['addJob', 'prioritise', { project_id: 1 }], ['refreshJobs']])
    await page.run(() => h.suggest.start({ limit: 1 }))
    expect(calls()).toEqual([['addJob', 'suggest', { project_id: 1, limit: 1 }], ['refreshJobs']])
    await page.run(() => h.suggest.onError('suggest broke'))
    expect(text()).toContain('suggest broke')

    h.fail = { addJob: new Error('no job'), saveTo: new Error('no save') }
    await page.click('Train')
    expect(text()).toContain('no job')
    expect(text()).not.toContain('suggest broke')
    await page.click(page.all('input[type=checkbox]')[1]!)
    expect(text()).toContain('no save')
    expect(text()).not.toContain('no job')
    expect(text()).not.toContain('Read from the files')
    expect(page.all<HTMLInputElement>('input[type=checkbox]')[1]!.disabled).toBe(false)
  })
})
