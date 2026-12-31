// @vitest-environment jsdom
// Characterization: the stage's markup, and the actions its wheel, drop and draw gestures send.
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { expect, it, vi } from 'vitest'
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

it('renders each state and sends its actions', async () => {
  const container = document.createElement('div')
  document.body.append(container)
  const root = createRoot(container)
  const html: [string, string][] = []
  const shot = (title: string) => html.push([title, container.innerHTML])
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
  const fire = (el: Element, event: Event) => act(async () => void el.dispatchEvent(event))
  const stage = () => container.firstElementChild!
  const wheel = async (target: Element) => {
    const event = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: -100, clientX: 40, clientY: 50 })
    await fire(target, event)
    h.log.push(['prevented', event.defaultPrevented])
  }
  const pointer = (type: string, x: number, y: number) => {
    const event = new MouseEvent(type, { bubbles: true, clientX: x, clientY: y })
    Object.defineProperty(event, 'pointerId', { value: 1 })
    return fire(stage().lastElementChild!, event)
  }

  await draw(initialStudio)
  shot('empty')
  await draw(filled)
  shot('filled')
  const frameEl = (id: string) => container.querySelector(`[data-frame-id="${id}"]`)!
  Element.prototype.getBoundingClientRect = box
  Element.prototype.setPointerCapture = () => h.log.push('capture')
  await wheel(frameEl('a'))
  await wheel(frameEl('b'))
  await wheel(stage())
  await draw({ ...filled, selFrame: 'a' })
  await wheel(frameEl('a'))
  shot('selected, photo')

  const drop = () => fire(stage(), new Event('drop', { bubbles: true, cancelable: true }))
  await drop()
  h.payload = { files: [1], url: '' }
  await drop()
  h.payload = { files: [], url: 'u' }
  await drop()

  await act(async () => h.frames[1].onDragOver())
  shot('dragging over b')
  await act(async () => h.frames[1].onDragOver())
  await act(async () => h.frames[0].onDragLeave())
  shot('left another')
  await act(async () => h.frames[1].onDragLeave())
  shot('left b')
  await act(async () => h.frames[1].onDragOver())
  await act(async () => h.frames[1].onDrop({ files: [2] }))
  shot('dropped on b')
  h.frames[0].onPickFile()
  h.frames[0].onContextMenu(3, 4)

  await draw({ ...filled, templateOnTop: false, drawing: true, selFrame: null })
  shot('drawing, photos on top')
  await pointer('pointermove', 50, 50)
  await pointer('pointerdown', 80, 60)
  shot('pressed')
  await pointer('pointermove', 30, 90)
  shot('moved')
  await pointer('pointerup', 30, 90)
  shot('released')
  await pointer('pointerdown', 20, 30)
  await pointer('pointermove', 500, 500)
  await pointer('pointercancel', 500, 500)
  await pointer('pointerdown', 20, 30)
  await pointer('pointermove', 20.5, 30.5)
  await pointer('pointerup', 20.5, 30.5)
  await pointer('pointerup', 20.5, 30.5)
  shot('tiny box ignored')

  expect(html).toMatchSnapshot('markup')
  expect(h.log).toMatchSnapshot('actions')
  await act(async () => root.unmount())
})
