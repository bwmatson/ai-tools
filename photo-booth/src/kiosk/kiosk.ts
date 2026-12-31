import { activateKeepAwakeAsync, deactivateKeepAwake } from 'expo-keep-awake'
import * as NavigationBar from 'expo-navigation-bar'
import { useFocusEffect } from 'expo-router'
import { useCallback, useEffect, useMemo } from 'react'
import { AppState, BackHandler, useWindowDimensions } from 'react-native'
import { kioskSizes, type KioskSizes } from './sizes.ts'

/** Guest-screen sizes for the current window (see sizes.ts). */
export function useKiosk(): KioskSizes {
  const { width, height } = useWindowDimensions()
  return useMemo(() => kioskSizes({ width, height }), [width, height])
}

async function hideSystemBars() {
  try {
    // Swiping from an edge shows the bars for a moment; they hide again on their own.
    await NavigationBar.setVisibilityAsync('hidden')
  } catch {
    // Not every device lets an app hide the navigation bar; the app still works.
  }
}

/**
 * Full-screen kiosk for the whole app: no system bars, screen kept awake. The
 * bars are hidden again whenever the app comes back to the foreground, since
 * Android shows them after a dialog or app switch.
 */
export function useKioskMode() {
  useEffect(() => {
    // Android rejects these while another activity (a file picker) has the screen; the next foreground sets it again.
    const keepAwake = () => void activateKeepAwakeAsync().catch(() => {})
    keepAwake()
    void hideSystemBars()
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') {
        keepAwake()
        void hideSystemBars()
      }
    })
    return () => {
      sub.remove()
      void deactivateKeepAwake().catch(() => {})
    }
  }, [])
}

/**
 * On a guest screen the system back gesture does nothing, so a guest can't
 * leave the event; only the operator's ⚙ hold exits.
 */
export function useBlockBack() {
  useFocusEffect(
    useCallback(() => {
      const sub = BackHandler.addEventListener('hardwareBackPress', () => true)
      return () => sub.remove()
    }, []),
  )
}

/** The guest screens' sizes, as `useKiosk` gives them. */
export type Kiosk = ReturnType<typeof useKiosk>
