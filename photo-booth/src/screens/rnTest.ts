/**
 * Just enough of React Native to drive a screen in jsdom: every host or stubbed
 * component becomes an element that records its props, and its handlers can be
 * called. For characterization tests only; layout is checked on a device.
 */
import { act, createElement, isValidElement, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

type Props = Record<string, any>

/** What the mocked native modules were asked to do. */
export const log: unknown[] = []
const propsOf = new WeakMap<Element, Props>()

const plain = (_key: string, value: unknown) => (typeof value === 'function' ? 'fn' : value === undefined ? '∅' : value)

export const stub = (name: string, handle: object = {}) =>
  function Stub({ children, ref, ...props }: Props) {
    // Elements passed as other props (a section's `right`) are rendered too.
    const slots = Object.entries(props).filter(([, v]) => isValidElement(v))
    const data = Object.fromEntries(Object.entries(props).filter(([, v]) => !isValidElement(v)))
    return createElement(
      `rn-${name}`,
      {
        'data-p': JSON.stringify(data, plain),
        ref: (el: Element | null) => {
          if (el) propsOf.set(el, { ...props, children })
          if (ref && typeof ref === 'object') ref.current = el ? handle : null
        },
      },
      ...slots.map(([, v]) => v as ReactNode),
      children as ReactNode,
    )
  }

export const alerts: { title: string; message: string; buttons?: Props[] }[] = []
export const responders: Props[] = []

export const reactNative = {
  View: stub('view', { measureInWindow: (cb: (...n: number[]) => void) => cb(1, 2, 30, 40) }),
  Text: stub('text'),
  TextInput: stub('input'),
  Pressable: stub('pressable'),
  ScrollView: stub('scroll'),
  KeyboardAvoidingView: stub('avoid'),
  Modal: stub('modal'),
  Alert: {
    alert: (title: string, message: string, buttons?: Props[]) => {
      alerts.push({ title, message, buttons })
      log.push(['alert', title, message, buttons?.map((b) => b.text)])
    },
  },
  PanResponder: {
    create: (config: Props) => {
      responders.push(config)
      return { panHandlers: {} }
    },
  },
  PixelRatio: { get: () => 2 },
}

const lines = (html: string) => html.replaceAll('><', '>\n<').replaceAll('&quot;', "'").split('\n')

export async function mount(node: ReactNode) {
  const container = document.createElement('div')
  document.body.append(container)
  const root = createRoot(container)
  const steps: string[] = []
  let last: string[] = []
  await act(async () => root.render(node))
  const elements = () => [...container.querySelectorAll('*')]
  const named = (el: Element, name: string) => {
    const p = propsOf.get(el)
    return !!p && (p.label === name || p.title === name || p.accessibilityLabel === name || p.placeholder === name || el.textContent === name)
  }
  /** The innermost element called `name` that has the handler. */
  const find = (name: string, handler = 'onPress') => {
    const found = elements().filter((el) => typeof propsOf.get(el)?.[handler] === 'function' && named(el, name))
    if (!found.length) throw new Error(`nothing with ${handler} called ${name}`)
    return propsOf.get(found.at(-1)!)!
  }
  return {
    steps,
    find,
    /** The props of every element of this kind, in order. */
    all: (kind: string) => elements().filter((el) => el.localName === `rn-${kind}`.toLowerCase()).map((el) => propsOf.get(el)!),
    text: () => container.textContent ?? '',
    /** What changed since the step before: lossless, and short. */
    shot: (title: string) => {
      const now = lines(container.innerHTML)
      let head = 0
      while (head < last.length && head < now.length && last[head] === now[head]) head++
      let tail = 0
      while (tail < last.length - head && tail < now.length - head && last[last.length - 1 - tail] === now[now.length - 1 - tail]) tail++
      steps.push(`== ${title} @${head} -${last.length - head - tail}\n${now.slice(head, now.length - tail).join('\n')}`)
      last = now
    },
    render: (next: ReactNode) => act(async () => root.render(next)),
    run: (fn: () => unknown) => act(async () => void (await fn())),
    press: (name: string, handler = 'onPress') => act(async () => void (await find(name, handler)[handler]())),
    unmount: () => act(async () => root.unmount()),
  }
}
