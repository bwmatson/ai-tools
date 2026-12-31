// @vitest-environment jsdom
// What the stage shows, and the actions its wheel, drop and draw gestures send.
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Stage } from './components/Stage.tsx'
import { initialStudio, type Studio } from './studio.ts'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const h = vi.hoisted(() => ({ log: [] as unknown[], frames: [] as any[], payload: { files: [] as unknown[], url: '' } }))
vi.mock('./images.ts', () => ({ readTransfer: () => h.payload, uid: () => 'u' }))
vi.mock('./components/FrameView.tsx', () => ({
  FrameView: (props: any) => {
    h.frames[props.index] = props
    return createElement('div', { 'data-frame-id': props.frame.id, 'data-p': JSON.stringify([props.photo?.id, !!props.placement, props.pickedPhoto]) })
  },
}))

const frame = (id: string, photoId: string | null = null) => ({ id, x: 0.1, y: 0.2, w: 0.3, h: 0.4, photoId, zoom: 1, px: 0, py: 0 })
const filled: Studio = {
  ...initialStudio,
  template: { src: 't.png', w: 1000, h: 800, name: 't' },
  frames: [frame('a', 'p'), frame('b')],
  photos: [{ id: 'p', src: 'p', w: 100, h: 100, name: 'p' }],
  selFrame: 'b',
}

const box = () => ({ left: 10, top: 20, width: 100, height: 80 }) as DOMRect
let container: HTMLDivElement
let root: ReturnType<typeof createRoot>

/** Each frame's outline: its border and label. */
const outlines = () =>
  [...container.querySelectorAll<HTMLElement>('div[aria-hidden="true"]')].map((el) => [
    `${el.style.borderWidth} ${el.style.borderStyle}`,
    el.textContent,
  ])
/** What each frame view was given: its photo, whether it is placed, and the picked photo. */
const views = () => [...container.querySelectorAll('[data-frame-id]')].map((el) => JSON.parse(el.getAttribute('data-p')!))
const layers = () => [...container.querySelectorAll('img')].map((img) => [img.getAttribute('src'), img.className.match(/z-\[\d\]/)![0]])

const stage = () => container.firstElementChild as HTMLElement
const fire = (el: Element, event: Event) => act(async () => void el.dispatchEvent(event))
const sent = () => h.log.splice(0)

const draw = (studio: Studio) =>
  act(async () =>
    root.render(
      createElement(Stage, {
        studio,
        dispatch: (a) => h.log.push(a),
        onPickFileFor: (id) => h.log.push(['pick', id]),
        onContextMenu: (...args) => h.log.push(['menu', ...args]),
        onDrop: (payload, id) => h.log.push(['drop', payload, id]),
      }),
    ),
  )

beforeEach(() => {
  container = document.createElement('div')
  document.body.append(container)
  root = createRoot(container)
  h.log.length = 0
  h.frames.length = 0
  Element.prototype.getBoundingClientRect = box
  Element.prototype.setPointerCapture = () => h.log.push('capture')
})
afterEach(async () => {
  await act(async () => root.unmount())
  container.remove()
})

it('shows an empty stage before a template', async () => {
  await draw(initialStudio)

  expect(stage().children).toHaveLength(0)
  expect([stage().style.maxWidth, stage().style.aspectRatio]).toEqual(['960px', '1200 / 800'])
})

it('shows the template over its frames, outlining empty and selected ones', async () => {
  await draw(filled)

  expect([stage().style.maxWidth, stage().style.aspectRatio]).toEqual(['800px', '1000 / 800'])
  expect(layers()).toEqual([['t.png', 'z-[3]']])
  expect(views()).toEqual([['p', true, null], [null, false, null]])
  expect(outlines()).toEqual([['0px dashed', ''], ['2px solid', 'Frame 2']])
  const first = container.querySelector<HTMLElement>('div[aria-hidden="true"]')!
  expect([first.style.left, first.style.top, first.style.width, first.style.height]).toEqual(['10%', '20%', '30%', '40%'])

  await draw({ ...filled, templateOnTop: false, selFrame: null, selPhoto: 'p' })
  expect(layers()).toEqual([['t.png', 'z-[1]']])
  expect(views()[1]).toEqual([null, false, 'p'])
  expect(outlines()).toEqual([['0px dashed', ''], ['1px dashed', '']])
})

it('zooms the frame under the wheel, selecting it first', async () => {
  await draw(filled)
  const wheel = async (target: Element) => {
    const event = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: -100, clientX: 40, clientY: 50 })
    await fire(target, event)
    return event.defaultPrevented
  }
  const frameEl = (id: string) => container.querySelector(`[data-frame-id="${id}"]`)!
  const zoom = { type: 'zoom', frameId: 'a', zoom: Math.exp(0.15), cx: 90, cy: 90 }

  expect(await wheel(frameEl('a'))).toBe(true)
  expect(sent()).toEqual([{ type: 'selectFrame', id: 'a' }, zoom])
  expect(await wheel(frameEl('b'))).toBe(false)
  expect(await wheel(stage())).toBe(false)
  expect(sent()).toEqual([])

  await draw({ ...filled, selFrame: 'a' })
  await wheel(frameEl('a'))
  expect(sent()).toEqual([zoom])
})

it('passes on what is dropped, and highlights the frame dragged over', async () => {
  await draw(filled)
  const drop = () => fire(stage(), new Event('drop', { bubbles: true, cancelable: true }))
  h.payload = { files: [], url: '' }
  await drop()
  expect(sent()).toEqual([])
  h.payload = { files: [1], url: '' }
  await drop()
  h.payload = { files: [], url: 'u' }
  await drop()
  expect(sent()).toEqual([
    ['drop', { files: [1], url: '' }, undefined],
    ['drop', { files: [], url: 'u' }, undefined],
  ])

  const over = () => outlines()[1]![0]
  await act(async () => h.frames[1].onDragOver())
  expect(over()).toBe('3px solid')
  await act(async () => h.frames[0].onDragLeave())
  expect(over()).toBe('3px solid')
  await act(async () => h.frames[1].onDragLeave())
  expect(over()).toBe('2px solid')
  await act(async () => h.frames[1].onDragOver())
  await act(async () => h.frames[1].onDrop({ files: [2] }))
  expect(over()).toBe('2px solid')
  h.frames[0].onPickFile()
  h.frames[0].onContextMenu(3, 4)
  expect(sent()).toEqual([['drop', { files: [2] }, 'b'], ['pick', 'a'], ['menu', 'a', 3, 4]])
})

it('draws a frame by dragging, ignoring a tiny one', async () => {
  await draw(filled)
  const surface = () => container.querySelector<HTMLElement>('.cursor-crosshair')
  expect(surface()).toBeNull()
  await draw({ ...filled, drawing: true })
  const pointer = (type: string, x: number, y: number) => {
    const event = new MouseEvent(type, { bubbles: true, clientX: x, clientY: y })
    Object.defineProperty(event, 'pointerId', { value: 1 })
    return fire(surface()!, event)
  }
  const draft = () => {
    const el = surface()!.firstElementChild as HTMLElement | null
    return el && [el.style.left, el.style.top, el.style.width, el.style.height]
  }

  await pointer('pointermove', 50, 50)
  expect(draft()).toBeNull()
  await pointer('pointerdown', 80, 60)
  expect(sent()).toEqual(['capture'])
  expect(draft()).toEqual(['70%', '50%', '0%', '0%'])
  await pointer('pointermove', 30, 90)
  expect(draft()).toEqual(['20%', '50%', '50%', '37.5%'])
  await pointer('pointerup', 30, 90)
  expect(draft()).toBeNull()
  const added = sent() as { type: string; rect: Record<string, number> }[]
  expect(added.map((a) => a.type)).toEqual(['addFrame'])
  for (const [key, value] of Object.entries({ x: 0.2, y: 0.5, w: 0.5, h: 0.375 })) expect(added[0]!.rect[key]).toBeCloseTo(value)

  // A cancelled drag ends the frame too, held inside the stage.
  await pointer('pointerdown', 20, 30)
  await pointer('pointermove', 500, 500)
  await pointer('pointercancel', 500, 500)
  expect((sent()[1] as { rect: object }).rect).toEqual({ x: 0.1, y: 0.125, w: 0.9, h: 0.875 })

  await pointer('pointerdown', 20, 30)
  await pointer('pointermove', 20.5, 30.5)
  await pointer('pointerup', 20.5, 30.5)
  await pointer('pointerup', 20.5, 30.5)
  expect(sent()).toEqual(['capture'])
})
