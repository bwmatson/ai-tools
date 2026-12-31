import { useEffect } from 'react'

// Keys a dialog, a field or the browser has a use for.
const taken = (e: KeyboardEvent) =>
  e.target instanceof HTMLSelectElement ||
  !!document.querySelector('dialog[open]') ||
  (e.target instanceof HTMLInputElement && e.target.type !== 'checkbox') ||
  e.ctrlKey ||
  e.metaKey ||
  e.altKey

// The labeller's keys. `released` is called when Space comes up.
export function useShortcuts(actions: Record<string, () => void>, released: () => void) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (taken(e)) return
      const action = actions[e.key]
      if (!action) return
      // Before the viewer, which pans and zooms on some of these keys.
      e.stopPropagation()
      e.preventDefault()
      action()
    }
    // Also when the window loses focus with Space still down.
    const up = (e: Event) => {
      if (e instanceof KeyboardEvent) {
        if (e.key !== ' ' || document.querySelector('dialog[open]')) return
        // A focused button would be pressed.
        e.preventDefault()
      }
      released()
    }
    addEventListener('keydown', key, true)
    addEventListener('keyup', up, true)
    addEventListener('blur', up)
    return () => {
      removeEventListener('keydown', key, true)
      removeEventListener('keyup', up, true)
      removeEventListener('blur', up)
    }
  })
}
