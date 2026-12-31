// @vitest-environment jsdom
// How each kind of picture choice takes a picture, and how the choice is tested and remembered.
import { createElement } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useCameraPlan } from '../camera/usePlan.ts'
import { log, mount } from './rnTest.ts'

const h = vi.hoisted(() => ({ sizes: [] as string[], remembered: null as string | null, result: 'ok' as 'ok' | 'empty' | 'throw' }))
const size = () => {
  if (h.result === 'throw') return Promise.reject(new Error('broken'))
  return Promise.resolve(h.result === 'ok' ? { width: 4, height: 3 } : null)
}

vi.mock('react-native', async () => (await import('./rnTest.ts')).reactNative)
vi.mock('expo-file-system', () => ({
  Paths: { cache: 'cache' },
  File: class {
    uri: string
    constructor(a: string, b?: string) {
      this.uri = b ? `${a}/${b}` : a
    }
    delete() {
      log.push(['delete', this.uri])
    }
  },
}))
vi.mock('expo-sqlite/kv-store', () => ({
  default: { getItemSync: () => h.remembered, setItemSync: (k: string, v: string) => log.push(['remember', k, v]) },
}))
vi.mock('../../modules/rawcamera', () => ({
  captureRaw: (...args: unknown[]) => {
    log.push(['raw', ...args])
    return size()
  },
}))
vi.mock('../../modules/snapshot', () => ({
  grab: (...args: unknown[]) => {
    log.push(['grab', ...args])
    return size()
  },
}))

let page: Awaited<ReturnType<typeof mount>>
let api: ReturnType<typeof useCameraPlan>
const states: unknown[] = []

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(5000)
  vi.spyOn(console, 'warn').mockImplementation(() => {})
  log.length = 0
  states.length = 0
})
afterEach(async () => {
  await page.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const camera = {
  current: {
    getAvailablePictureSizesAsync: () => Promise.resolve(h.sizes),
    takePictureAsync: (o: object) => {
      log.push(['take', o])
      if (h.result === 'throw') return Promise.reject(new Error('broken'))
      return Promise.resolve(h.result === 'ok' ? { uri: 'still', width: 8, height: 6, extra: 1 } : undefined)
    },
  },
} as never

type Choice = 'still' | 'raw' | 'screen'
const view = () => ({ current: { measureInWindow: (cb: (...n: number[]) => void) => cb(1, 2, 30, 40) } })
/** The distinct choices the hook has shown: [size, raw, screen, previewActive]. */
const seen = () => [...new Set(states.map((s) => JSON.stringify(s)))].map((s) => JSON.parse(s) as unknown[])
const calls = () => log.splice(0) as unknown[][]

/** One picture: what it called, ending in the shot or the failure. */
async function take(ms = 20_000) {
  await page.run(async () => {
    const shot = api.capture().then(
      (s) => log.push(['shot', s]),
      (e: Error) => log.push(['failed', e.message]),
    )
    await vi.advanceTimersByTimeAsync(ms)
    await shot
  })
  return calls()
}

/** What a capture at this choice calls on the native side, and the shot it gives. */
const expected: Record<Choice, (size: string, facing: string) => { call: unknown[]; shot: object }> = {
  still: () => ({ call: ['take', { quality: 0.9 }], shot: { uri: 'still', width: 8, height: 6 } }),
  raw: (size, facing) => ({
    call: ['raw', facing, size, expect.stringMatching(/^cache\/raw-\d+\.jpg$/), facing === 'front'],
    shot: { uri: expect.stringMatching(/^cache\/raw-\d+\.jpg$/), width: 4, height: 3 },
  }),
  screen: () => ({
    call: ['grab', { x: 2, y: 4, width: 60, height: 80 }, expect.stringMatching(/^cache\/grab-\d+\.jpg$/), 90],
    shot: { uri: expect.stringMatching(/^cache\/grab-\d+\.jpg$/), width: 4, height: 3 },
  }),
}

it.each([
  ['still', 'front', '2048x1536', '2048x1536'],
  ['raw', 'front', '2048x1536', 'raw'],
  ['raw', 'back', '2048x1536', 'raw'],
  ['screen', 'back', '1920x1080', 'screen'],
] as const)('takes a %s picture facing %s', async (kind, facing, size, remembered) => {
  // A screen choice is reached by failing past the still and the raw one.
  h.remembered = kind === 'still' ? null : 'raw'
  h.result = 'ok'
  h.sizes = kind === 'screen' ? ['1920x1080'] : ['4000x3000', '2048x1536', '1920x1080']
  const area = view()
  function Probe() {
    api = useCameraPlan(camera, area, facing, false)
    states.push([api.choice?.size, api.choice?.raw ?? false, api.screen, api.previewActive])
    return null
  }
  page = await mount(createElement(Probe))
  await page.run(() => vi.advanceTimersByTimeAsync(10))
  if (kind === 'screen') {
    h.result = 'throw'
    for (let i = 0; i < 4; i++) await take(1000)
    h.result = 'ok'
  }
  calls()
  expect(api.screen).toBe(kind === 'screen')
  const { call, shot } = expected[kind](size, facing)
  const worked = [call, ['remember', `camera.size.${facing}`, remembered], ['shot', shot]]

  expect(await take()).toEqual(worked)
  h.result = 'empty'
  expect(await take()).toEqual([call, ['failed', 'no picture']])
  h.result = 'ok'
  expect(await take()).toEqual(worked)
  h.result = 'throw'
  expect(await take()).toEqual([call, ['failed', 'broken']])
  h.result = 'ok'
  // One failure between successes never changes the choice.
  expect(await take()).toEqual(worked)
  // The preview stops while a raw frame is taken, and only then.
  let shooting: Promise<unknown>
  await page.run(() => void (shooting = api.capture()))
  expect(api.previewActive).toBe(kind !== 'raw')
  await page.run(async () => {
    await vi.advanceTimersByTimeAsync(1000)
    await shooting
  })
  expect(api.previewActive).toBe(true)
  calls()

  area.current = null as never
  expect(await take()).toEqual(kind === 'screen' ? [['failed', 'no camera view to photograph']] : worked)
})

it.each([
  ['still', null],
  ['raw', 'raw'],
] as const)('tests while idle and follows a switch of facing: %s', async (kind, remembered) => {
  h.remembered = remembered
  h.result = 'ok'
  h.sizes = ['4000x3000', '2048x1536', '1920x1080']
  const area = view()
  function Probe({ facing, idle }: { facing: string; idle: boolean }) {
    api = useCameraPlan(camera, area, facing, idle)
    return null
  }
  const show = (facing: string, idle: boolean) => page.render(createElement(Probe, { facing, idle }))
  const settle = () => page.run(() => vi.advanceTimersByTimeAsync(30_000))
  const saved = kind === 'raw' ? 'raw' : '2048x1536'
  const picture = (facing: string) => {
    const { call, shot } = expected[kind]('2048x1536', facing)
    return [call, ['remember', `camera.size.${facing}`, saved], ['shot', shot]]
  }

  page = await mount(createElement(Probe, { facing: 'front', idle: true }))
  await settle()
  // What was remembered is trusted; otherwise one test picture is taken and thrown away.
  expect(calls()).toEqual(
    remembered ? [] : [['take', { quality: 0.9 }], ['delete', 'still'], ['remember', 'camera.size.front', saved]],
  )
  expect(await take()).toEqual(picture('front'))
  await show('back', false)
  await settle()
  expect(await take()).toEqual(picture('back'))
  await show('back', true)
  await settle()
  expect(calls()).toEqual([])
})

it('moves on through the choices while idle until a test picture works', async () => {
  h.remembered = null
  h.result = 'throw'
  h.sizes = ['4000x3000', '2048x1536', '1920x1080']
  const area = view()
  function Probe() {
    api = useCameraPlan(camera, area, 'front', true)
    states.push([api.choice?.size, api.choice?.raw ?? false])
    return null
  }
  page = await mount(createElement(Probe))
  for (let i = 0; i < 3; i++) await page.run(() => vi.advanceTimersByTimeAsync(3_000))
  h.result = 'ok'
  for (let i = 0; i < 3; i++) await page.run(() => vi.advanceTimersByTimeAsync(3_000))

  expect(seen()).toEqual([
    [null, false],
    ['2048x1536', false],
    ['4000x3000', false],
    ['1920x1080', false],
    ['2048x1536', true],
  ])
  expect(log.map((c) => (c as unknown[])[0])).toEqual(['take', 'take', 'take', 'raw', 'delete', 'remember'])
  expect(log.at(-1)).toEqual(['remember', 'camera.size.front', 'raw'])
})
