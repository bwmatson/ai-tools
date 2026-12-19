import { useEffect, useReducer, useRef, useState } from 'react'
import type { EventConfig } from '../events/config.ts'
import { reduceSession, startSession, type Session } from './machine.ts'
import type { Shot } from '../camera/usePlan.ts'
import { discardSession, keepPhoto } from './photos.ts'

/**
 * Runs a session: a one-second clock while a countdown or a shown photo is
 * counting (paused while the quit dialog is open), and the camera whenever the
 * machine reaches `capturing`.
 */
export function useSession(
  event: EventConfig,
  /** Takes one picture; rejects when it fails. */
  capture: () => Promise<Shot>,
  sessionId: string,
  /** A saved session to pick up, with its photos' sizes. */
  resume?: { session: Session; sizes: Record<string, { w: number; h: number }> },
) {
  const frames = event.template?.frames.length ?? 0
  const [session, dispatch] = useReducer(
    reduceSession,
    null,
    (): Session => resume?.session ?? startSession(event.mode, frames, event.countdownSeconds, event.showSeconds),
  )

  // Each kept photo's pixel size, which the review needs to place it in a frame.
  const [sizes, setSizes] = useState<Record<string, { w: number; h: number }>>(resume?.sizes ?? {})

  const counting = (session.phase === 'countdown' || session.phase === 'showing') && !session.confirmingQuit
  useEffect(() => {
    if (!counting) return
    const t = setInterval(() => dispatch({ type: 'tick' }), 1000)
    return () => clearInterval(t)
  }, [counting, session.phase, session.index])

  // One capture per entry to `capturing`; the quit dialog doesn't cancel it, the photo still lands.
  const capturing = useRef(false)
  useEffect(() => {
    if (session.phase !== 'capturing' || capturing.current) return
    capturing.current = true
    const frame = session.index
    void (async () => {
      try {
        const shot = await capture()
        const uri = keepPhoto(shot.uri, sessionId, frame)
        setSizes((m) => ({ ...m, [uri]: { w: shot.width, h: shot.height } }))
        dispatch({ type: 'captured', uri })
      } catch (e) {
        console.warn('capture failed', e)
        dispatch({ type: 'captureFailed' })
      } finally {
        capturing.current = false
      }
    })()
  }, [session.phase, session.index, capture, sessionId])

  // A confirmed quit deletes the photos.
  useEffect(() => {
    if (session.phase === 'ended' && session.photos.some(Boolean)) discardSession(sessionId)
  }, [session.phase, session.photos, sessionId])

  /** A photo the guest chose from Photos or Drive/files, for `frame` (a new one, or a replacement). */
  const pick = (frame: number, shot: Shot) => {
    const uri = keepPhoto(shot.uri, sessionId, frame)
    setSizes((m) => ({ ...m, [uri]: { w: shot.width, h: shot.height } }))
    dispatch({ type: 'picked', frame, uri })
  }

  return { session, dispatch, sizes, pick }
}
