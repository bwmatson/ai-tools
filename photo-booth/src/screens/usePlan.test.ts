// @vitest-environment jsdom
// Characterization: how each kind of picture choice takes a picture.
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

it.each([
  ['still', null, 'front'],
  ['raw', 'raw', 'front'],
  ['raw, back', 'raw', 'back'],
  ['screen', 'screen-first', 'back'],
])('%s', async (_name, remembered, facing) => {
  // 'screen' stored from before raw frames is read as raw, so a screen choice is reached by failing past raw.
  h.remembered = remembered === 'screen-first' ? 'raw' : remembered
  h.result = 'ok'
  h.sizes = remembered === 'screen-first' ? ['1920x1080'] : ['4000x3000', '2048x1536', '1920x1080']
  const view = { current: { measureInWindow: (cb: (...n: number[]) => void) => cb(1, 2, 30, 40) } }
  function Probe() {
    api = useCameraPlan(camera, view, facing, false)
    states.push([api.choice?.size, api.choice?.raw, api.choice?.screen, api.screen, api.previewActive])
    return null
  }
  page = await mount(createElement(Probe))
  await page.run(() => vi.advanceTimersByTimeAsync(10))
  if (remembered === 'screen-first') {
    h.result = 'throw'
    for (let i = 0; i < 4; i++) {
      await page.run(async () => {
        const failed = api.capture().catch((e: Error) => log.push(['failed', e.message]))
        await vi.advanceTimersByTimeAsync(1000)
        await failed
      })
    }
    h.result = 'ok'
  }
  const take = () =>
    page.run(async () => {
      const shot = api.capture().then(
        (s) => log.push(['shot', s]),
        (e: Error) => log.push(['failed', e.message]),
      )
      await vi.advanceTimersByTimeAsync(20_000)
      await shot
    })
  for (const result of ['ok', 'empty', 'ok', 'throw', 'ok'] as const) {
    h.result = result
    await take()
  }
  view.current = null as never
  await take()
  expect(log).toMatchSnapshot('calls')
  expect([...new Set(states.map((s) => JSON.stringify(s)))]).toMatchSnapshot('states')
})

it.each([
  ['still', null],
  ['raw', 'raw'],
])('tests while idle and follows a switch of facing: %s', async (_name, remembered) => {
  h.remembered = remembered
  h.result = 'ok'
  h.sizes = ['4000x3000', '2048x1536', '1920x1080']
  const view = { current: { measureInWindow: (cb: (...n: number[]) => void) => cb(1, 2, 30, 40) } }
  function Probe({ facing, idle }: { facing: string; idle: boolean }) {
    api = useCameraPlan(camera, view, facing, idle)
    states.push([api.choice?.size, api.choice?.raw, api.choice?.screen, api.screen, api.previewActive])
    return null
  }
  const show = (facing: string, idle: boolean) => page.render(createElement(Probe, { facing, idle }))
  const settle = () => page.run(() => vi.advanceTimersByTimeAsync(30_000))
  const take = () =>
    page.run(async () => {
      const shot = api.capture().then(
        (s) => log.push(['shot', s]),
        (e: Error) => log.push(['failed', e.message]),
      )
      await vi.advanceTimersByTimeAsync(20_000)
      await shot
    })
  page = await mount(createElement(Probe, { facing: 'front', idle: true }))
  await settle()
  expect(log.splice(0)).toMatchSnapshot('idle, front')
  await take()
  expect(log.splice(0)).toMatchSnapshot('picture, front')
  await show('back', false)
  await settle()
  await take()
  expect(log.splice(0)).toMatchSnapshot('switched in a session')
  await show('back', true)
  await settle()
  expect(log.splice(0)).toMatchSnapshot('idle, back')
  expect([...new Set(states.map((s) => JSON.stringify(s)))]).toMatchSnapshot('states')
})

it('moves on through the choices while idle until a test picture works', async () => {
  h.remembered = null
  h.result = 'throw'
  h.sizes = ['4000x3000', '2048x1536', '1920x1080']
  const view = { current: { measureInWindow: (cb: (...n: number[]) => void) => cb(1, 2, 30, 40) } }
  function Probe() {
    api = useCameraPlan(camera, view, 'front', true)
    states.push([api.choice?.size, api.choice?.raw, api.choice?.screen])
    return null
  }
  page = await mount(createElement(Probe))
  for (let i = 0; i < 3; i++) await page.run(() => vi.advanceTimersByTimeAsync(3_000))
  h.result = 'ok'
  for (let i = 0; i < 3; i++) await page.run(() => vi.advanceTimersByTimeAsync(3_000))
  expect(log).toMatchSnapshot('calls')
  expect([...new Set(states.map((s) => JSON.stringify(s)))]).toMatchSnapshot('states')
})
