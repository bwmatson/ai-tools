// @vitest-environment jsdom
// The guests' screen: start, the session's clock and camera, review, send, quit.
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
const wait = (ms: number) => page.run(() => vi.advanceTimersByTimeAsync(ms))
const seconds = async (n: number) => {
  for (let i = 0; i < n; i++) await wait(1000)
}
const panel = () => page.all('ReviewPanel')[0]!
const text = () => page.text()
/** What was asked of the mocks since the last look. */
const calls = () => log.splice(0) as unknown[][]
const only = (name: string) => calls().filter((c) => c[0] === name)
const countdown = () => page.all('text').find((t) => t.testID === 'countdown')?.children
const progress = () => page.all('text').find((t) => t.testID === 'progress')?.children
const camera = () => page.all('CameraView')[0]!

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
  expect(calls()).toEqual([['events.get', 'ev'], ['sessions.forEvent', 'ev']])
  expect(camera()).toMatchObject({ facing: 'front', mirror: true, pictureSize: '100x100', ratio: '1:1', active: true })
  expect(text()).toContain('2 photos · 2s timer')
  expect(text()).toContain('✉ 1')
  await page.press('Settings (hold for 3 seconds)')
  expect(text()).toContain('Hold ⚙ for 3 seconds to leave the event.')
  await page.press('Outbox (hold for 3 seconds)')
  expect(text()).toContain('Hold ✉ for 3 seconds to open the outbox.')
  await page.press('Settings (hold for 3 seconds)', 'onLongPress')
  await page.press('Outbox (hold for 3 seconds)', 'onLongPress')
  expect(calls()).toEqual([['back'], ['push', '/outbox']])

  await page.press('TOUCH TO START')
  expect(text()).not.toContain('TOUCH TO START')
  expect([countdown(), progress(), text().includes('Get ready!')]).toEqual([2, 'Photo 1 of 2', true])
  await seconds(1)
  expect(countdown()).toBe(1)
  calls()
  await seconds(1)
  expect(only('capture')).toHaveLength(1)
  expect(page.all('Image')[0]!.source).toEqual({ uri: 'kept-0-shot1' })
  expect(text()).toContain('Next photo in 2…')
  await wait(300)
  expect(only('sessions.save')).toEqual([['sessions.save', 'showing', ['kept-0-shot1', null], '', 'f0', 1]])
  await seconds(2)
  expect([countdown(), progress()]).toEqual([2, 'Photo 2 of 2'])
  await seconds(2)
  expect(text()).toContain('All done!')
  await seconds(2)
  await wait(300)
  expect(progress()).toBe('Your photos')
  expect(only('sessions.save').at(-1)).toEqual(['sessions.save', 'review', ['kept-0-shot1', 'kept-1-shot2'], '', 'f1', 2])
  const held = () => panel().review.frames.map((f: any) => f.photoId)
  expect(held()).toEqual(['kept-0-shot1', 'kept-1-shot2'])
  expect(panel()).toMatchObject({ mode: 'countdown', email: '', sending: false, error: '', templateUri: 't.png' })

  await page.run(() => panel().onEmail('a@b.co'))
  await wait(300)
  expect(only('sessions.save').at(-1)![3]).toBe('a@b.co')
  await page.run(() => panel().dispatch({ type: 'swap', a: 'f0', b: 'f1' }))
  await wait(300)
  expect(held()).toEqual(['kept-1-shot2', 'kept-0-shot1'])

  await page.run(() => panel().onRetake(0))
  expect(page.all('ReviewPanel')).toHaveLength(0)
  expect([countdown(), progress()]).toEqual([2, 'Photo 1 of 2'])
  await seconds(2)
  // A retake says nothing about what is next.
  expect(text()).not.toContain('All done!')
  expect(text()).not.toContain('Next photo')
  await seconds(2)
  await wait(300)
  // Only the retaken frame changes, so the swap holds.
  expect(held()).toEqual(['kept-0-shot3', 'kept-0-shot1'])

  calls()
  await page.run(() => panel().onSelect(1, 'photos'))
  await wait(300)
  expect(only('pick')).toEqual([['pick', 'photos']])
  expect(held()).toEqual(['kept-0-shot3', 'kept-1-own'])
  h.picked = null
  await page.run(() => panel().onSelect(1, 'files'))
  expect([held()[1], panel().error]).toEqual(['kept-1-own', ''])
  h.fail.pick = new Error('too big')
  await page.run(() => panel().onSelect(1, 'files'))
  expect(panel().error).toBe('Could not use that photo: too big')

  calls()
  h.fail.render = new Error('no space')
  await page.run(() => panel().onSend('a@b.co'))
  await wait(300)
  expect([panel().error, panel().sending]).toEqual(['Could not save the picture: no space', false])
  expect(only('send')).toEqual([])
  h.fail = {}
  await page.run(() => panel().onSend('a@b.co'))
  await wait(300)
  const sent = calls()
  expect(sent.map((c) => c[0])).toEqual(['render', 'send', 'discard', 'sessions.delete'])
  expect(sent[0]).toEqual(['render', 't.png', expect.stringMatching(/^s-/)])
  expect(sent[1]![1]).toEqual({ id: sent[0]![2], to: 'a@b.co', accountId: 'acc', subject: 's', body: 'b', file: 'file.jpg' })
  expect(text()).toContain('✔ Sent to a@b.co')
  expect(text()).toContain('TOUCH TO START')
})

it('pauses to ask before quitting', async () => {
  h.event = eventConfig({ mode: 'manual' })
  h.cam.screen = true
  await open()
  expect(text()).toContain('2 photos · tap to take each photo')
  await page.press('TOUCH TO START')
  expect([text().includes('Touch to take photo'), countdown()]).toEqual([true, undefined])
  await page.press('Quit session')
  expect(text()).toContain('Quit this session?')
  await page.press('Keep going')
  expect(text()).not.toContain('Quit this session?')

  let release = (_: unknown) => {}
  h.cam.capture = () => new Promise((r) => (release = r))
  await page.render(createElement(EventScreen))
  await page.press('Take photo')
  // Photographed from the screen: no header over the camera.
  expect(progress()).toBeUndefined()
  h.cam.screen = false
  await page.render(createElement(EventScreen))
  expect(progress()).toBe('Photo 1 of 2')
  await page.run(() => release({ uri: 'x', width: 2, height: 2 }))
  expect(page.all('Image')[0]!.source).toEqual({ uri: 'kept-0-x' })

  await page.press('Quit session')
  await seconds(5)
  // The clock is stopped while it asks.
  expect(text()).toContain('Next photo in 2…')
  calls()
  await page.press('Quit')
  await wait(300)
  expect(calls()).toEqual([['discard'], ['sessions.delete', 's-']])
  expect(text()).toContain('TOUCH TO START')
  expect(text()).not.toContain('Sent')
})

it('goes straight to the collage in manual select, and on to the next after sending', async () => {
  h.event = eventConfig({ mode: 'select' })
  h.outcome = 'queued'
  await open()
  await wait(300)
  expect(text()).not.toContain('TOUCH TO START')
  expect(progress()).toBe('Your photos')
  expect(panel()).toMatchObject({ mode: 'select', review: { selectedId: 'f0' } })
  expect(only('sessions.save')).toEqual([['sessions.save', 'review', [null, null], '', 'f0', 0]])

  await page.run(() => panel().onSelect(0, 'photos'))
  await wait(300)
  // An empty frame filled: the selection moves on.
  expect(panel().review.selectedId).toBe('f1')

  calls()
  await page.run(() => panel().onSend('a@b.co'))
  await wait(300)
  expect(calls().map((c) => c[0])).toEqual(['render', 'send', 'discard', 'sessions.delete', 'sessions.save'])
  expect(text()).toContain('⏳ Saved. It will be sent when the booth is connected.')
  expect(panel().review.frames.map((f: any) => f.photoId)).toEqual([null, null])
  await wait(4000)
  expect(text()).not.toContain('⏳ Saved.')

  calls()
  await page.press('Quit session')
  await page.press('Quit')
  await wait(300)
  // Nothing was taken, so there is nothing to discard.
  expect(calls().map((c) => c[0])).toEqual(['sessions.delete'])
  expect(text()).toContain('2 photos · choose your own photos')
  expect(text()).toContain('TOUCH TO START')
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
  // The photo on show moves on to the next frame's countdown, with the quit dialog closed.
  expect([progress(), countdown()]).toEqual(['Photo 2 of 2', 2])
  expect(text()).not.toContain('Quit this session?')
  expect(text()).not.toContain('TOUCH TO START')
  expect(only('sessions.save')).toEqual([['sessions.save', 'countdown', ['p', null], 'x@y.z', 'f0', 1]])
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
  await page.run(() => panel().onRetake(0))
  await seconds(4)
  await wait(300)
  // Only the retaken frame changes; the other keeps the guest's photo and placing.
  expect(panel().review.frames[1]).toEqual(review.frames[1])
  expect(panel().review.frames[0].photoId).toBe('kept-0-shot1')
})

it('says how each mode works and warns of stuck mail', async () => {
  h.event = eventConfig({ mode: 'manual', template: { file: 't', width: 1, height: 1, frames: [{ x: 0, y: 0, w: 1, h: 1 }] } })
  h.outbox = { items: [1], summary: { waiting: 1, needsAttention: 2 } }
  h.cam.choice = undefined
  await open()
  expect(text()).toContain('1 photo · tap to take each photo')
  expect(text()).toContain('✉ 3  ⚠ 2')
  expect(camera()).toMatchObject({ pictureSize: undefined, ratio: undefined })
})
