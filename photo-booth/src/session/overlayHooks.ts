/** What a session on screen does beside drawing itself. */
import { useEffect, useRef, useState, type RefObject } from 'react'
import type { CaptureMode } from '../events/config.ts'
import { photosToPlace, type ReviewAction } from '../review/state.ts'
import type { Phase, Session } from './machine.ts'
import { sessionStore } from './sessionStore.ts'
import type { SavedSession } from './store.ts'

/** What the last guest was told, shown for a few seconds. */
export function useNotice(notice: string) {
  const [shown, setShown] = useState(notice)
  useEffect(() => {
    if (!shown) return
    const t = setTimeout(() => setShown(''), 4000)
    return () => clearTimeout(t)
  }, [shown])
  return shown
}

/**
 * Each photo the session holds goes into its frame: the first time at review, and again after a retake replaces one.
 * Only a photo that is new or retaken is placed: comparing with the frames would undo a swap.
 */
export function usePlacedPhotos(
  session: Session,
  sizes: SavedSession['sizes'],
  mode: CaptureMode,
  /** Picked up again: what the session holds is in its frames already. */
  resumed: boolean,
  dispatch: (a: ReviewAction) => void,
) {
  const placed = useRef<(string | null)[]>(resumed ? session.photos : [])
  useEffect(() => {
    for (const { index, photo } of photosToPlace(session.photos, sizes, placed.current)) {
      // In manual select, filling an empty frame moves the selection to the next empty one.
      const wasEmpty = !placed.current[index]
      placed.current[index] = photo.uri
      dispatch({ type: 'retaken', index, photo, advance: mode === 'select' && wasEmpty })
    }
  }, [session.photos, sizes, mode, dispatch])
}

/** Saved after every change (a moment later, so a burst of drags is one write), and forgotten when the session ends. */
export function useSavedSession({
  sessionId,
  eventId,
  session,
  sizes,
  review,
  email,
}: {
  sessionId: string
  eventId: string
  session: Session
  sizes: SavedSession['sizes']
  review: NonNullable<SavedSession['review']>
  email: string
}) {
  useEffect(() => {
    if (session.phase === 'ended') {
      void sessionStore().then((s) => s.delete(sessionId))
      return
    }
    const t = setTimeout(() => {
      void sessionStore().then((s) => s.save({ id: sessionId, eventId, session, sizes, review, email }, Date.now()))
    }, 250)
    return () => clearTimeout(t)
  }, [session, sizes, review, email, sessionId, eventId])
}

/** Tells the event when the session ends, with what `note` holds for the next guest. */
export function useEnded(phase: Phase, note: RefObject<string>, onEnded: (note: string) => void) {
  useEffect(() => {
    if (phase === 'ended') onEnded(note.current)
  }, [phase, note, onEnded])
}
