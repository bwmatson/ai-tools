// @vitest-environment jsdom
// Characterization of the Jobs, job, Projects and Models screens and the folder search.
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
const step = (title: string) => {
  page.shot(title)
  expect({ calls: h.log.splice(0), hash: location.hash }).toMatchSnapshot(title)
}
const done = () => expect(page.steps.join('\n')).toMatchSnapshot('markup')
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

  it('lists them, filtered and polled', async () => {
    h.answers = { jobs, projects: [{ id: 1, name: 'Pets' }] }
    page = await mount(createElement(Jobs, { projectId: undefined }))
    step('all')
    await page.type(page.all('select')[0]!, 'tune')
    step('type chosen')
    await page.render(createElement(Jobs, { projectId: 1, kind: 'train' }))
    step('filtered')
    h.fail.jobs = new Error('down')
    await wait(2000)
    step('poll failed')
    await page.render(createElement(Jobs, { projectId: 9 }))
    step('none')
    done()
  })

  it('shows nothing before the first answer', async () => {
    h.fail = { jobs: new Error('down'), projects: new Error('down') }
    page = await mount(createElement(Jobs, { projectId: undefined }))
    step('error')
    done()
  })
})

describe('JobDetail', () => {
  const variants: [string, object][] = [
    ['queued train', { status: 'queued', not_before: '2026-01-02T05:00:00Z', params: { project_id: 1, settings: { epochs: 3 } } }],
    ['done train', { result: { version: 7, evaluation: { new: { map50: 0.5, map50_95: 0.3, classes: {} } }, settings: { lr0: 0.1 }, extra: { a: 1 } }, history: [{ at: '2026-01-02T03:05:00Z', message: 'one', progress: 0.5 }, { at: '2026-01-02T03:06:00Z', message: 'two', progress: null }] }],
    ['failed tune', { kind: 'tune', status: 'failed', params: { project_id: 5, steps: 2 } }],
    ['tune with trials', { kind: 'tune', result: { trials: [{ settings: { lr0: 0.01 }, score: 0.4 }], settings: { lr0: 0.01 } } }],
    ['trial', { kind: 'suggest', result: { trial: [1], model: 'x' } }],
    ['trial without project', { kind: 'suggest', params: {}, result: { trial: [1] } }],
  ]
  for (const [name, more] of variants) {
    it(name, async () => {
      h.answers = { job: job(4, more), projects: [{ id: 1, name: 'Pets' }] }
      page = await mount(createElement(JobDetail, { jobId: 4 }))
      step('shown')
      done()
    })
  }

  it('says when it cannot be read', async () => {
    h.fail = { job: new Error('gone') }
    h.answers = { projects: [] }
    page = await mount(createElement(JobDetail, { jobId: 4 }))
    step('gone')
    done()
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

  it('asks for a folder first', async () => {
    page = await mount(createElement(Similar, { folder: '', onChosen: () => {} }))
    step('no folder')
    done()
  })

  it('offers examples, searches, and narrows the results', async () => {
    const chosen: unknown[] = []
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
    step('empty')
    await page.type(combobox(1), 'cat, dog')
    await page.click('Show examples to pick from')
    step('examples offered')
    await page.click(page.all('button[title="a.jpg"]')[0]!)
    await page.click(page.all('button[title="b.jpg"]')[0]!)
    await page.click(page.all('button[title="b.jpg"]')[0]!)
    step('picked')
    await page.type(combobox(0), ' fish ')
    await page.click('Search')
    step('queued')
    await wait(2000)
    step('found')
    await page.click(page.all('button[title="b.jpg"]')[0]!)
    step('one left out')
    await page.type(page.all('select')[0]!, 'both')
    await page.type(page.all('select')[1]!, 'file name')
    step('both, by name')
    await page.type(page.all('input[type=range]')[0]!, '90')
    step('threshold')
    await page.type(page.all('input[type=number]')[0]!, '1')
    step('best one')
    await page.type(page.all('input[type=number]')[0]!, '')
    step('best none typed')
    await page.click('Clear them')
    step('cleared')
    expect(chosen).toMatchSnapshot('chosen')
    done()
  })

  it('says when no photo has the class, and when things fail', async () => {
    h.answers = { folderClasses: [], folderImages: [] }
    page = await mount(createElement(Similar, { folder: 'f', onChosen: () => {} }))
    await page.type(combobox(1), 'cat, dog')
    await page.click('Show examples to pick from')
    step('none')
    h.fail = { folderImages: new Error('no folder'), addJob: new Error('no job') }
    await page.click('Show examples to pick from')
    step('images failed')
    await page.type(combobox(0), 'x')
    await page.key('Enter', combobox(0))
    step('search failed')
    done()
  })

  it('shows results with one ranking and no probabilities', async () => {
    h.answers = {
      folderClasses: [],
      addJob: job(8, { kind: 'similar', result: { images: [{ path: 'z.jpg', score: 1 }] } }),
    }
    page = await mount(createElement(Similar, { folder: 'f', onChosen: () => {} }))
    await page.type(combobox(0), 'x')
    await page.click('Search')
    step('plain')
    done()
  })

  it('says when no match is over the threshold', async () => {
    h.answers = {
      folderClasses: [],
      addJob: job(8, { kind: 'similar', result: { images: [{ path: 'z.jpg', score: 1, probability: 0.001 }] } }),
    }
    page = await mount(createElement(Similar, { folder: 'f', onChosen: () => {} }))
    await page.type(combobox(0), 'x')
    await page.click('Search')
    await page.type(page.all('input[type=range]')[0]!, '100')
    step('nothing')
    done()
  })
})

describe('Home', () => {
  const projects = [{ id: 3, name: 'Pets', done: 1, images: 4, drafts: 2 }]
  const text = (i: number) => page.all('input:not([type=checkbox])')[i]!

  it('browses folders, reads labels and makes a project', async () => {
    h.answers = {
      projects,
      folders: { path: '', folders: ['c'], images: 2 },
      labels: { images: 2, with_labels: 1, unreadable: 0, sources: ['tags'], labels: [['cat', 1], ['dog', 2]] },
      place: { base: 'c', photos: 'c' },
      create: { id: 9 },
    }
    vi.stubGlobal('confirm', () => true)
    page = await mount(createElement(Home))
    step('start')
    await page.click('Delete')
    step('deleted')
    await page.click('📁 c')
    step('in c')
    await page.click('📁 c')
    step('in c/c')
    await page.click('c')
    step('back to c')
    await page.click('Choose classes from the labels in this folder')
    step('labels read')
    await page.click('cat (1)')
    await page.click('dog (2)')
    await page.click(page.all('input[type=checkbox]')[0]!)
    step('classes chosen')
    await page.click('Start labelling')
    step('created')
    await page.type(text(1), 'My pets')
    await page.type(text(2), ' a, ,b ')
    h.fail.create = new RequestError('taken', 3)
    await page.click('Start labelling')
    step('refused')
    await page.click('drives')
    step('drives')
    done()
  })

  it('shows errors', async () => {
    h.answers = { projects: [] }
    h.fail = { folders: new Error('no drives') }
    page = await mount(createElement(Home))
    step('no projects, no folders')
    done()
  })

  it('shows label and place errors', async () => {
    h.answers = { projects: [], folders: { path: '', folders: ['c'], images: 0 } }
    h.fail = { labels: new Error('bad labels'), place: new Error('bad place') }
    page = await mount(createElement(Home))
    await page.click('📁 c')
    await page.click('Choose classes from the labels in this folder')
    step('errors')
    done()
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

  it('loads with nothing yet, and reports failure', async () => {
    h.fail = { project: new Error('no project') }
    h.worker = false
    page = await mount(createElement(ProjectModel, { projectId: 1 }))
    step('failed')
    done()
  })

  it('starts each kind of job, and changes where boxes are saved', async () => {
    h.jobs = jobs
    h.answers = {
      project: project(),
      addJob: job(9),
      saveTo: { project: project({ prioritised: 4 }), created: 1, updated: 2, unread: [], classes: [] },
      folderOrder: project(),
    }
    page = await mount(createElement(ProjectModel, { projectId: 1 }))
    step('loaded')
    await page.click('Make champion')
    step('promoted')
    await page.type(page.all('select')[0]!, 'nano')
    await page.type(page.all('input[type=number]')[0]!, '7')
    await page.click('Train')
    await page.type(page.all('select')[1]!, 'modal')
    await page.type(page.all('input[type=number]')[1]!, '2')
    await page.click('Tune')
    step('trained and tuned')
    await page.click(page.all('input[type=checkbox]')[1]!)
    step('saved')
    await page.click('Back to folder order')
    step('folder order')
    h.jobs = []
    await page.render(createElement(ProjectModel, { projectId: 1 }))
    await page.click('Choose what to label next')
    step('prioritised')
    await page.run(() => h.suggest.start({ limit: 1 }))
    await page.run(() => h.suggest.onError('suggest broke'))
    step('suggest')
    h.fail = { addJob: new Error('no job'), saveTo: new Error('no save') }
    await page.click('Train')
    step('job refused')
    await page.click(page.all('input[type=checkbox]')[1]!)
    step('save refused')
    done()
  })
})
