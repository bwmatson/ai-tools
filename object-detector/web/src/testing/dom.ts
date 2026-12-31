// Just enough to drive a component in jsdom.
import { act, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

export async function mount(node: ReactNode) {
  const container = document.createElement('div')
  document.body.append(container)
  const root = createRoot(container)
  await act(async () => root.render(node))
  const all = <T extends Element>(selector: string) => [...container.querySelectorAll<T & HTMLElement>(selector)]
  const find = (text: string, selector = 'button, a') => {
    const found = all(selector).find(
      (el) => el.textContent?.includes(text) || el.getAttribute('aria-label') === text,
    )
    if (!found) throw new Error(`no ${selector} with ${text}`)
    return found as HTMLElement
  }
  return {
    container,
    all,
    find,
    render: (next: ReactNode) => act(async () => root.render(next)),
    unmount: () => act(async () => root.unmount()),
    run: (fn: () => unknown) => act(async () => void (await fn())),
    click: (el: HTMLElement | string) => act(async () => (typeof el === 'string' ? find(el) : el).click()),
    // Through the native setter, so React sees the change.
    type: (el: Element, value: string) =>
      act(async () => {
        const proto = Object.getPrototypeOf(el) as object
        Object.getOwnPropertyDescriptor(proto, 'value')!.set!.call(el, value)
        el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input', { bubbles: true }))
      }),
    fire: (el: EventTarget, event: Event) => act(async () => void el.dispatchEvent(event)),
    key: (key: string, el: EventTarget = document.body, type = 'keydown') =>
      act(async () => void el.dispatchEvent(new KeyboardEvent(type, { key, bubbles: true, cancelable: true }))),
  }
}
