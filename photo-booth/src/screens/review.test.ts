// @vitest-environment jsdom
// The review panel and the gestures on the frames.
import { createElement } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { FrameView } from '../review/FrameView.tsx'
import { ReviewPanel } from '../review/ReviewPanel.tsx'
import { initReview, reduceReview, type ReviewState } from '../review/state.ts'
import { log, mount, responders } from './rnTest.ts'

vi.mock('react-native', async () => (await import('./rnTest.ts')).reactNative)
vi.mock('expo-image', async () => ({ Image: (await import('./rnTest.ts')).stub('Image') }))
vi.mock('../kiosk/kiosk.ts', () => ({ useKiosk: () => ({ gutter: 10, target: 60, text: 20, title: 30, primary: 90, countdown: 200 }) }))

const rects = [
  { x: 0, y: 0, w: 0.5, h: 0.5 },
  { x: 0.5, y: 0.5, w: 0.5, h: 0.5 },
  { x: 0.5, y: 0, w: 0.5, h: 0.5 },
]
const photo = (uri: string) => ({ uri, w: 400, h: 300 })
const tpl = { w: 1000, h: 800 }
const full = (): ReviewState => initReview(rects, [photo('a'), photo('b'), null], tpl)

let page: Awaited<ReturnType<typeof mount>>
const calls = () => log.splice(0) as unknown[][]
const text = () => page.text()
/** Whether each of these buttons can be pressed. */
const enabled = (...names: string[]) => names.map((name) => !page.find(name).disabled)
const lifted = () => page.all('Image').filter((i) => i.style?.borderRadius === 12).map((i) => i.source.uri)
/** The outlines over the template: left edge and colour. */
const outlines = () => page.all('view').filter((v) => v.style?.borderWidth === 3).map((v) => [v.style.left, v.style.top, v.style.borderColor])
const BLUE = '#3b82f6'
const AMBER = '#f59e0b'
const HINT = 'Drag to move · pinch to zoom · hold and drag, or Swap, to trade photos'

beforeEach(() => {
  vi.useFakeTimers()
  log.length = 0
  responders.length = 0
})
afterEach(async () => {
  await page.unmount()
  document.body.innerHTML = ''
  vi.useRealTimers()
})

it('offers the actions for the selected frame', async () => {
  let review = full()
  let email = ''
  const props = (more: object = {}) => ({
    review,
    dispatch: (a: unknown) => log.push(['dispatch', a]),
    templateUri: 't',
    onRetake: (i: number) => log.push(['retake', i]),
    onSelect: (...args: unknown[]) => log.push(['select', ...args]),
    mode: 'countdown' as const,
    email,
    onEmail: (v: string) => log.push(['email', v]),
    onSend: (v: string) => log.push(['send', v]),
    sending: false,
    error: '',
    ...more,
  })
  const view = (more: object = {}) => createElement(ReviewPanel, props(more))
  page = await mount(view())
  // No picture until there is room for one.
  expect(page.all('Image')).toHaveLength(0)
  const layout = () => page.all('view').find((p) => p.onLayout)!
  await page.run(() => layout().onLayout({ nativeEvent: { layout: { width: 500, height: 600 } } }))
  expect(page.all('view').find((v) => v.style?.height === 400)!.style.width).toBe(500)
  expect(outlines()).toEqual([[0, 0, BLUE]])
  expect(enabled('＋ Select', '↺ Retake', '⇄ Swap', 'Fit', 'SEND')).toEqual([true, true, true, true, false])
  expect(text()).toContain(HINT)

  await page.press('＋ Select')
  expect(() => page.find('Fit')).toThrow()
  await page.press('From Photos')
  await page.press('＋ Select')
  await page.press('From files / Drive')
  await page.press('＋ Select')
  await page.press('Cancel')
  expect(calls()).toEqual([['select', 0, 'photos'], ['select', 0, 'files']])
  await page.press('↺ Retake')
  await page.press('Fit')
  expect(calls()).toEqual([['retake', 0], ['dispatch', { type: 'fit', id: 'f0' }]])

  // FrameView is real here, so the tap arrives through its gestures.
  await page.press('⇄ Swap')
  expect(text()).toContain('Tap a photo…')
  await tapFrame(750, 500)
  expect(calls()).toEqual([['dispatch', { type: 'select', id: 'f1' }], ['dispatch', { type: 'swap', a: 'f0', b: 'f1' }]])
  expect(text()).toContain('⇄ Swap')
  await page.press('⇄ Swap')
  await tapFrame(100, 100)
  await page.press('⇄ Swap')
  await page.press('Tap a photo…')
  await tapFrame(750, 500)
  expect(calls()).toEqual([['dispatch', { type: 'select', id: 'f0' }], ['dispatch', { type: 'select', id: 'f1' }]])

  review = { ...review, selectedId: 'f2' }
  await page.render(view())
  expect(enabled('＋ Select', '📷 Take photo', '⇄ Swap', 'Fit')).toEqual([true, true, true, false])
  expect(outlines()).toEqual([[250, 0, BLUE]])
  review = { ...review, selectedId: null }
  await page.render(view())
  expect(enabled('＋ Select', '↺ Retake', '⇄ Swap', 'Fit')).toEqual([false, false, false, false])
  expect(outlines()).toEqual([])

  review = reduceReview(full(), { type: 'retaken', index: 2, photo: photo('c') })
  await page.render(view({ mode: 'select' }))
  expect(text()).toContain(HINT)
  expect(enabled('SEND')).toEqual([false])
  await page.press('@gmail.com')
  await page.run(() => page.all('input')[0]!.onChangeText('me@x.io'))
  expect(calls()).toEqual([['email', '@gmail.com'], ['email', 'me@x.io']])
  email = ' me@x.io '
  await page.render(view())
  expect(page.all('input')[0]!.value).toBe(' me@x.io ')
  expect(enabled('SEND')).toEqual([true])
  await page.press('@yahoo.com')
  await page.press('SEND')
  expect(calls()).toEqual([['email', 'me@x.io@yahoo.com'], ['send', 'me@x.io']])
  await page.render(view({ sending: true, error: 'oops' }))
  expect(enabled('SENDING…')).toEqual([false])
  expect(text()).toContain('oops')

  review = { ...initReview(rects.slice(0, 1), [null], tpl) }
  await page.render(view({ mode: 'select' }))
  expect(text()).toContain('1 of 1 frame still need a photo')
  expect(enabled('📷 Take photo', '⇄ Swap', 'SEND')).toEqual([true, false, false])
  review = full()
  await page.render(view({ mode: 'select' }))
  expect(text()).toContain('1 of 3 frame still need a photo')
  expect(enabled('SEND')).toEqual([false])
})

/** A tap at a point given in template pixels (the picture is 500 wide: half size). */
async function tapFrame(x: number, y: number) {
  const touch = { nativeEvent: { touches: [{ locationX: x / 2, locationY: y / 2 }] } }
  await page.run(() => responders.at(-1)!.onPanResponderGrant(touch))
  await page.run(() => responders.at(-1)!.onPanResponderRelease({ nativeEvent: { touches: [] } }))
}

it('turns touches into pans, pinches, lifts and swaps', async () => {
  const state = full()
  const onTap = (id: string) => log.push(['tap', id])
  page = await mount(createElement(FrameView, { review: state, dispatch: (a) => log.push(['dispatch', a]), templateUri: 't', width: 500, onTap }))
  expect(page.all('Image').map((i) => i.source.uri)).toEqual(['a', 'b', 't'])
  const r = responders[0]!
  const e = (...points: [number, number][]) => ({ nativeEvent: { touches: points.map(([locationX, locationY]) => ({ locationX, locationY })) } })
  const grant = (...p: [number, number][]) => page.run(() => r.onPanResponderGrant(e(...p)))
  const move = (...p: [number, number][]) => page.run(() => r.onPanResponderMove(e(...p)))
  const release = (...p: [number, number][]) => page.run(() => r.onPanResponderRelease(e(...p)))
  const hold = (ms: number) => page.run(() => vi.advanceTimersByTimeAsync(ms))
  const acts = () => calls().map(([what, a]) => (what === 'dispatch' ? a : [what, a]))
  const select = (id: string) => ({ type: 'select', id })
  const pan = (dx: number, dy: number) => ({ type: 'pan', id: 'f0', dx, dy })
  const zoom = (to: number, cx: number, cy: number) => ({ type: 'zoom', id: 'f0', zoom: to, cx, cy })
  expect([r.onStartShouldSetPanResponder(), r.onMoveShouldSetPanResponder(), r.onPanResponderTerminationRequest()]).toEqual([true, true, false])

  // Outside any frame.
  await grant([100, 300])
  await move([200, 300])
  await move([200, 300], [240, 300])
  await hold(500)
  await release()
  expect(acts()).toEqual([])

  await grant([50, 50])
  await move([60, 55])
  expect(acts()).toEqual([select('f0')])
  await move([90, 50])
  await move([100, 70])
  await hold(500)
  await release()
  expect(acts()).toEqual([pan(60, -10), pan(20, 40)])
  expect(lifted()).toEqual([])

  await grant([50, 50])
  await move([50, 50], [90, 50])
  expect(acts()).toEqual([select('f0')])
  await move([40, 50], [120, 50])
  await move([40, 60], [120, 60])
  await move([60, 60])
  await release()
  expect(acts()).toEqual([zoom(2, 160, 100), pan(20, 0), zoom(2, 160, 120), pan(0, 20)])

  await grant([50, 50])
  await move([50, 50], [50, 50])
  await move([40, 50], [50, 50])
  await release()
  expect(acts()).toEqual([select('f0'), zoom(10, 90, 100), pan(-10, 0)])

  await grant([50, 50])
  await move([55, 55])
  await hold(349)
  expect(lifted()).toEqual([])
  await hold(1)
  expect(lifted()).toEqual(['a'])
  await move([300, 300])
  expect(outlines().map((o) => o[2])).toEqual([BLUE, AMBER])
  await move([100, 300])
  expect(outlines().map((o) => o[2])).toEqual([BLUE])
  await move([300, 300])
  await release([300, 300])
  expect(lifted()).toEqual([])
  expect(acts()).toEqual([select('f0'), { type: 'swap', a: 'f0', b: 'f1' }])

  // Let go where it was: neither a swap nor a tap.
  await grant([50, 50])
  await hold(350)
  await release()
  expect(acts()).toEqual([select('f0')])

  await grant([50, 50])
  await hold(350)
  await move([50, 50], [90, 50])
  expect(lifted()).toEqual([])
  await release()
  expect(acts()).toEqual([select('f0')])

  // An empty frame is not lifted, and a touch taken away counts as a tap.
  await grant([350, 50])
  await hold(500)
  expect(lifted()).toEqual([])
  await page.run(() => r.onPanResponderTerminate(e()))
  expect(acts()).toEqual([select('f2'), ['tap', 'f2']])
})
