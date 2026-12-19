import NetInfo from '@react-native-community/netinfo'
import { summarize, type OutboxItem, type OutboxSummary } from 'photo-core'
import { useCallback, useEffect, useState } from 'react'
import { AppState } from 'react-native'
import { registerBackgroundSending } from './background.ts'
import { setupNotifications } from './notify.ts'
import { outboxStore } from './outboxStore.ts'
import { flushNow, onOutboxChange, retryOnceAfterUpdate } from './runtime.ts'

const FLUSH_EVERY_MS = 60_000

/**
 * Keeps the outbox moving while the app is open: a flush at start (after the
 * once-per-update retry), whenever the network comes back, whenever the app
 * returns to the foreground, and every minute. Mounted once, at the root.
 */
export function useOutboxRunner() {
  useEffect(() => {
    let wasConnected = true
    void (async () => {
      await setupNotifications()
      await retryOnceAfterUpdate()
      await flushNow()
      await registerBackgroundSending()
    })()
    const net = NetInfo.addEventListener((s) => {
      const connected = s.isConnected !== false && s.isInternetReachable !== false
      if (connected && !wasConnected) void flushNow()
      wasConnected = connected
    })
    const app = AppState.addEventListener('change', (state) => {
      if (state === 'active') void flushNow()
    })
    const timer = setInterval(() => void flushNow(), FLUSH_EVERY_MS)
    return () => {
      net()
      app.remove()
      clearInterval(timer)
    }
  }, [])
}

/** The outbox's rows and counts, kept current as they change. */
export function useOutbox(): { items: OutboxItem[]; summary: OutboxSummary; refresh: () => void } {
  const [items, setItems] = useState<OutboxItem[]>([])
  const refresh = useCallback(() => {
    void outboxStore()
      .then((s) => s.list())
      .then(setItems)
  }, [])
  useEffect(() => {
    refresh()
    return onOutboxChange(refresh)
  }, [refresh])
  return { items, summary: summarize(items), refresh }
}
