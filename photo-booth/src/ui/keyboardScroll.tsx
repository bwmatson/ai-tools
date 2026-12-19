import { createContext, useCallback, useContext, useEffect, useRef, useState, type ComponentRef, type RefObject } from 'react'
import { Keyboard, TextInput, type NativeScrollEvent, type NativeSyntheticEvent, type ScrollView } from 'react-native'

type ScrollViewRef = ComponentRef<typeof ScrollView>

/** Space kept between the focused field and the keyboard's top edge. */
const GAP = 24

/**
 * Keeps the text field being typed in above the keyboard, in a ScrollView.
 *
 * The keyboard covers the bottom of the screen but not the scroll content, so
 * the page has to leave room at its end (`bottomPadding`) and scroll the field
 * into view: when the keyboard opens, and again when focus moves to another
 * field while it stays open (`Field` calls `ensureVisible` on focus).
 */
export function useKeyboardScroll(scroll: RefObject<ScrollViewRef | null>) {
  const [keyboard, setKeyboard] = useState(0)
  const top = useRef(0) // the keyboard's top edge on screen; 0 while it's closed
  const y = useRef(0) // how far the page is scrolled

  const ensureVisible = useCallback(() => {
    // A moment for the focus and the layout to settle before measuring.
    setTimeout(() => {
      const field = TextInput.State.currentlyFocusedInput?.()
      if (!field || !top.current) return
      field.measureInWindow((_x, fy, _w, fh) => {
        const hidden = fy + fh + GAP - top.current
        if (hidden > 0) scroll.current?.scrollTo({ y: y.current + hidden, animated: true })
      })
    }, 120)
  }, [scroll])

  useEffect(() => {
    const show = Keyboard.addListener('keyboardDidShow', (e) => {
      top.current = e.endCoordinates.screenY
      setKeyboard(e.endCoordinates.height)
      ensureVisible()
    })
    const hide = Keyboard.addListener('keyboardDidHide', () => {
      top.current = 0
      setKeyboard(0)
    })
    return () => {
      show.remove()
      hide.remove()
    }
  }, [ensureVisible])

  return {
    keyboard,
    ensureVisible,
    onScroll: (e: NativeSyntheticEvent<NativeScrollEvent>) => {
      y.current = e.nativeEvent.contentOffset.y
    },
  }
}

/** Lets a `Field` ask its page to scroll it into view when it gains focus. */
export const EnsureVisibleContext = createContext<(() => void) | null>(null)
export const useEnsureVisible = () => useContext(EnsureVisibleContext)
