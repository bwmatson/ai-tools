// @vitest-environment jsdom
// Characterization of the review panel and the gestures on the frames.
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
const step = (title: string) => {
  page.shot(title)
  expect(log.splice(0)).toMatchSnapshot(title)
}
const done = () => expect(page.steps.join('\n')).toMatchSnapshot('markup')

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
  step('no room yet')
  const layout = () => page.all('view').find((p) => p.onLayout)!
  await page.run(() => layout().onLayout({ nativeEvent: { layout: { width: 500, height: 600 } } }))
  step('laid out, a frame still empty')
  await page.press('＋ Select')
  step('choosing')
  await page.press('From Photos')
  await page.press('＋ Select')
  await page.press('From files / Drive')
  await page.press('＋ Select')
  await page.press('Cancel')
  step('chosen')
  await page.press('↺ Retake')
  await page.press('Fit')
  step('retake and fit')
  await page.press('⇄ Swap')
  step('swapping')
  // FrameView is real here, so the tap arrives through its gestures.
  await tapFrame(750, 500)
  step('tapped another')
  await page.press('⇄ Swap')
  await tapFrame(100, 100)
  step('tapped the same')
  await page.press('⇄ Swap')
  await page.press('Tap a photo…')
  step('swap off')
  await tapFrame(750, 500)
  step('tap without swapping')
  review = { ...review, selectedId: 'f2' }
  await page.render(view())
  step('empty frame selected')
  review = { ...review, selectedId: null }
  await page.render(view())
  step('nothing selected')
  review = reduceReview(full(), { type: 'retaken', index: 2, photo: photo('c') })
  await page.render(view({ mode: 'select' }))
  step('all filled')
  await page.press('@gmail.com')
  await page.run(() => page.all('input')[0]!.onChangeText('me@x.io'))
  email = ' me@x.io '
  await page.render(view())
  step('address')
  await page.press('@yahoo.com')
  await page.press('SEND')
  step('send')
  await page.render(view({ sending: true, error: 'oops' }))
  step('sending')
  review = { ...initReview(rects.slice(0, 1), [null], tpl) }
  await page.render(view({ mode: 'select' }))
  step('one empty frame, select mode')
  review = full()
  await page.render(view({ mode: 'select' }))
  step('one of three empty, select mode')
  done()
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
  step('shown')
  const r = responders[0]!
  const e = (...points: [number, number][]) => ({ nativeEvent: { touches: points.map(([locationX, locationY]) => ({ locationX, locationY })) } })
  const grant = (...p: [number, number][]) => page.run(() => r.onPanResponderGrant(e(...p)))
  const move = (...p: [number, number][]) => page.run(() => r.onPanResponderMove(e(...p)))
  const release = (...p: [number, number][]) => page.run(() => r.onPanResponderRelease(e(...p)))
  const hold = (ms: number) => page.run(() => vi.advanceTimersByTimeAsync(ms))
  expect([r.onStartShouldSetPanResponder(), r.onMoveShouldSetPanResponder(), r.onPanResponderTerminationRequest()]).toEqual([true, true, false])

  // Outside any frame.
  await grant([100, 300])
  await move([200, 300])
  await move([200, 300], [240, 300])
  await hold(500)
  await release()
  step('outside')

  await grant([50, 50])
  await move([60, 55])
  step('within the slop')
  await move([90, 50])
  await move([100, 70])
  await hold(500)
  await release()
  step('pan')

  await grant([50, 50])
  await move([50, 50], [90, 50])
  step('pinch starts')
  await move([40, 50], [120, 50])
  await move([40, 60], [120, 60])
  await move([60, 60])
  await release()
  step('pinched')

  await grant([50, 50])
  await move([50, 50], [50, 50])
  await move([40, 50], [50, 50])
  await release()
  step('pinch from nothing')

  await grant([50, 50])
  await move([55, 55])
  await hold(350)
  step('lifted')
  await move([300, 300])
  step('over another')
  await move([100, 300])
  step('over nothing')
  await move([300, 300])
  await release([300, 300])
  step('dropped: swap')

  await grant([50, 50])
  await hold(350)
  await release()
  step('lifted and let go where it was')

  await grant([50, 50])
  await hold(350)
  await move([50, 50], [90, 50])
  step('lift turned into pinch')
  await release()

  await grant([350, 50])
  await hold(500)
  step('an empty frame is not lifted')
  await page.run(() => r.onPanResponderTerminate(e()))
  step('terminated: a tap')
  done()
})
