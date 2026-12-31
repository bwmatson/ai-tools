// @vitest-environment jsdom
// Characterization of the guests' screen: start, the session's clock and camera, review, send, quit.
import { createElement } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import EventScreen from '../../app/event.tsx'
import { initReview, reduceReview, type ReviewState } from '../review/state.ts'
import { log, mount } from './rnTest.ts'

const h = vi.hoisted(() => ({
  event: {} as any,
  saved: null as any,
  outbox: { items: [] as unknown[], summary: { waiting: 0, needsAttention: 0 } },
  cam: {} as any,
  outcome: 'sent',
  fail: {} as Record<string, Error>,
  shot: 0,
  picked: null as any,
}))

const call = async <T>(name: string, args: unknown[], value: T): Promise<T> => {
  log.push([name, ...args])
  if (h.fail[name]) throw h.fail[name]
  return value
}

vi.mock('react-native', async () => (await import('./rnTest.ts')).reactNative)
vi.mock('react-native-safe-area-context', () => ({ useSafeAreaInsets: () => ({ top: 4, bottom: 6 }) }))
vi.mock('expo-camera', async () => ({ CameraView: (await import('./rnTest.ts')).stub('CameraView') }))
vi.mock('expo-image', async () => ({ Image: (await import('./rnTest.ts')).stub('Image') }))
vi.mock('expo-router', () => ({
  router: { push: (to: unknown) => log.push(['push', to]), back: () => log.push(['back']) },
  useLocalSearchParams: () => ({ id: 'ev' }),
}))
vi.mock('../events/eventStore.ts', () => ({ eventStore: async () => ({ get: (id: string) => call('events.get', [id], h.event) }) }))
vi.mock('../kiosk/kiosk.ts', () => ({
  useBlockBack: () => {},
  useKiosk: () => ({ gutter: 10, target: 60, text: 20, title: 30, primary: 90, countdown: 200 }),
}))
vi.mock('../outbox/enqueue.ts', () => ({ renderForOutbox: (...args: unknown[]) => call('render', [args[1], args[2]], 'file.jpg') }))
vi.mock('../outbox/runtime.ts', () => ({ enqueueAndSend: (item: unknown) => call('send', [item], h.outcome) }))
vi.mock('../outbox/useOutbox.ts', () => ({ useOutbox: () => h.outbox }))
vi.mock('../review/ReviewPanel.tsx', async () => ({ ReviewPanel: (await import('./rnTest.ts')).stub('ReviewPanel') }))
vi.mock('../camera/usePlan.ts', () => ({ useCameraPlan: () => h.cam }))
vi.mock('../review/pickPhoto.ts', () => ({ pickPhoto: (source: string) => call('pick', [source], h.picked) }))
vi.mock('../session/sessionStore.ts', () => ({
  sessionStore: async () => ({
    forEvent: (id: string) => call('sessions.forEvent', [id], h.saved),
    save: (s: any) => call('sessions.save', [s.session.phase, s.session.photos, s.email, s.review.selectedId, Object.keys(s.sizes).length], null),
    delete: (id: string) => call('sessions.delete', [id.slice(0, 2)], null),
  }),
}))
vi.mock('../session/photos.ts', () => ({
  keepPhoto: (uri: string, _s: string, frame: number) => `kept-${frame}-${uri}`,
  discardSession: () => log.push(['discard']),
}))

const eventConfig = (more: object = {}) => ({
  id: 'ev',
  name: 'Party',
  camera: 'front',
  mode: 'countdown',
  countdownSeconds: 2,
  showSeconds: 2,
  accountId: 'acc',
  subject: 's',
  body: 'b',
  template: {
    file: 't.png',
    width: 1000,
    height: 1000,
    frames: [
      { x: 0, y: 0, w: 0.5, h: 0.5 },
      { x: 0.5, y: 0.5, w: 0.5, h: 0.5 },
    ],
  },
  ...more,
})

let page: Awaited<ReturnType<typeof mount>>
const step = (title: string) => {
  page.shot(title)
  expect(log.splice(0)).toMatchSnapshot(title)
}
const done = () => expect(page.steps.join('\n').replace(/s-[a-z0-9]+-[a-z0-9]{4}/g, 's-id')).toMatchSnapshot('markup')
const wait = (ms: number) => page.run(() => vi.advanceTimersByTimeAsync(ms))
const seconds = async (n: number) => {
  for (let i = 0; i < n; i++) await wait(1000)
}
const panel = () => page.all('ReviewPanel')[0]!

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(1_000_000)
  vi.spyOn(Math, 'random').mockReturnValue(0.5)
  log.length = 0
  h.shot = 0
  Object.assign(h, {
    event: eventConfig(),
    saved: null,
    outbox: { items: [], summary: { waiting: 0, needsAttention: 0 } },
    outcome: 'sent',
    fail: {},
    picked: { uri: 'own', width: 40, height: 30 },
    cam: {
      choice: { size: '100x100', ratio: '1:1' },
      onReady: () => {},
      previewActive: true,
      screen: false,
      capture: () => call('capture', [], { uri: `shot${++h.shot}`, width: 400, height: 300 }),
    },
  })
})
afterEach(async () => {
  await page.unmount()
  document.body.innerHTML = ''
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const open = async () => {
  page = await mount(createElement(EventScreen))
  await wait(0)
}

it('runs a countdown session to a sent picture', async () => {
  h.outbox = { items: [1], summary: { waiting: 1, needsAttention: 0 } }
  await open()
  step('start screen')
  await page.press('Settings (hold for 3 seconds)')
  step('settings hint')
  await page.press('Outbox (hold for 3 seconds)')
  step('outbox hint')
  await page.press('Settings (hold for 3 seconds)', 'onLongPress')
  await page.press('Outbox (hold for 3 seconds)', 'onLongPress')
  step('held')
  await page.press('TOUCH TO START')
  step('counting')
  await seconds(1)
  step('one')
  await seconds(1)
  step('captured, showing')
  await wait(300)
  await seconds(2)
  step('second countdown')
  await seconds(2)
  step('second shown')
  await seconds(2)
  await wait(300)
  step('review')
  await page.run(() => panel().onEmail('a@b.co'))
  await wait(300)
  step('address typed')
  await page.run(() => panel().dispatch({ type: 'swap', a: 'f0', b: 'f1' }))
  await wait(300)
  step('swapped, and left swapped')
  await page.run(() => panel().onRetake(0))
  step('retaking')
  await seconds(2)
  step('retake shown')
  await seconds(2)
  await wait(300)
  step('retaken')
  await page.run(() => panel().onSelect(1, 'photos'))
  await wait(300)
  step('own photo')
  h.picked = null
  await page.run(() => panel().onSelect(1, 'files'))
  h.fail.pick = new Error('too big')
  await page.run(() => panel().onSelect(1, 'files'))
  step('pick failed')
  h.fail.render = new Error('no space')
  await page.run(() => panel().onSend('a@b.co'))
  await wait(300)
  step('send failed')
  h.fail = {}
  await page.run(() => panel().onSend('a@b.co'))
  await wait(300)
  step('sent')
  done()
})

it('pauses to ask before quitting', async () => {
  h.event = eventConfig({ mode: 'manual' })
  h.cam.screen = true
  await open()
  step('start screen')
  await page.press('TOUCH TO START')
  step('waiting')
  await page.press('Quit session')
  step('asking')
  await page.press('Keep going')
  step('kept')
  let release = (_: unknown) => {}
  h.cam.capture = () => new Promise((r) => (release = r))
  await page.render(createElement(EventScreen))
  await page.press('Take photo')
  step('capturing from the screen: no header')
  h.cam.screen = false
  await page.render(createElement(EventScreen))
  step('capturing')
  await page.run(() => release({ uri: 'x', width: 2, height: 2 }))
  step('shown')
  await page.press('Quit session')
  await seconds(5)
  step('asking while shown')
  await page.press('Quit')
  await wait(300)
  step('quit')
  done()
})

it('goes straight to the collage in manual select, and on to the next after sending', async () => {
  h.event = eventConfig({ mode: 'select' })
  h.outcome = 'queued'
  await open()
  await wait(300)
  step('opened in review')
  await page.run(() => panel().onSelect(0, 'photos'))
  await wait(300)
  step('first picked, selection moves on')
  await page.run(() => panel().onSend('a@b.co'))
  await wait(300)
  step('sent: fresh collage with a notice')
  await wait(4000)
  step('notice gone')
  await page.press('Quit session')
  await page.press('Quit')
  await wait(300)
  step('quit to the start screen')
  done()
})

it('resumes a saved session', async () => {
  h.saved = {
    id: 'old',
    email: 'x@y.z',
    sizes: { p: { w: 10, h: 10 } },
    review: null,
    session: { phase: 'showing', mode: 'countdown', countdownSeconds: 2, showSeconds: 2, total: 2, index: 0, photos: ['p', null], remaining: 1, retake: null, confirmingQuit: true },
  }
  h.event = eventConfig({ mode: 'countdown' })
  h.outbox = { items: [1], summary: { waiting: 1, needsAttention: 2 } }
  await open()
  await wait(300)
  step('resumed')
  done()
})

it('resumes in review with the arrangement the guest left', async () => {
  h.event = eventConfig()
  const size = { w: 40, h: 30 }
  const taken = initReview(h.event.template.frames, [{ uri: 'p', ...size }, { uri: 'q', ...size }], { w: 1000, h: 1000 })
  const swapped = reduceReview(taken, { type: 'swap', a: 'f0', b: 'f1' })
  const review: ReviewState = reduceReview(swapped, { type: 'zoom', id: 'f0', zoom: 2, cx: 100, cy: 100 })
  h.saved = {
    id: 'old',
    email: 'x@y.z',
    sizes: { p: size, q: size },
    review,
    session: { phase: 'review', mode: 'countdown', countdownSeconds: 2, showSeconds: 2, total: 2, index: 1, photos: ['p', 'q'], remaining: 0, retake: null, confirmingQuit: false },
  }
  await open()
  await wait(300)
  expect(panel().review).toEqual(review)
  expect(panel().email).toBe('x@y.z')
  step('resumed')
  await page.run(() => panel().onRetake(0))
  await seconds(4)
  await wait(300)
  // Only the retaken frame changes; the other keeps the guest's photo and placing.
  expect(panel().review.frames[1]).toEqual(review.frames[1])
  expect(panel().review.frames[0].photoId).toBe('kept-0-shot1')
  step('retaken')
  done()
})

it('says how each mode works and warns of stuck mail', async () => {
  h.event = eventConfig({ mode: 'manual', template: { file: 't', width: 1, height: 1, frames: [{ x: 0, y: 0, w: 1, h: 1 }] } })
  h.outbox = { items: [1], summary: { waiting: 1, needsAttention: 2 } }
  h.cam.choice = undefined
  await open()
  step('manual, one photo')
  done()
})
