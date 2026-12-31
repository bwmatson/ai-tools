import { CameraView } from 'expo-camera'
import { useLocalSearchParams } from 'expo-router'
import { useEffect, useReducer, useRef, useState } from 'react'
import { View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import type { EventConfig } from '../src/events/config.ts'
import { eventStore } from '../src/events/eventStore.ts'
import { useBlockBack, useKiosk } from '../src/kiosk/kiosk.ts'
import { renderForOutbox } from '../src/outbox/enqueue.ts'
import { enqueueAndSend } from '../src/outbox/runtime.ts'
import { useOutbox } from '../src/outbox/useOutbox.ts'
import { ReviewPanel } from '../src/review/ReviewPanel.tsx'
import { useCameraPlan, type Shot } from '../src/camera/usePlan.ts'
import { pickPhoto, type PhotoSource } from '../src/review/pickPhoto.ts'
import { initReview, reduceReview } from '../src/review/state.ts'
import { restoreSession } from '../src/session/machine.ts'
import { sessionStore } from '../src/session/sessionStore.ts'
import type { SavedSession } from '../src/session/store.ts'
import { useSession } from '../src/session/useSession.ts'
import { useEnded, useNotice, usePlacedPhotos, useSavedSession } from '../src/session/overlayHooks.ts'
import { Countdown, Notice, QuitDialog, SessionHeader, ShownPhoto, Shutter } from '../src/session/overlay.tsx'
import { StartScreen } from '../src/session/StartScreen.tsx'

const newSessionId = () => `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`

export default function EventScreen() {
  useBlockBack()
  const { id } = useLocalSearchParams<{ id: string }>()
  const [event, setEvent] = useState<EventConfig | null>(null)
  useEffect(() => {
    if (id) void eventStore().then((s) => s.get(id)).then(setEvent)
  }, [id])
  if (!event) return <View className="flex-1 bg-mirror" />
  return <Booth event={event} />
}

/** A session left unfinished (the app was closed or the device restarted) is picked up where it was. */
function useResume(event: EventConfig, open: (sessionId: string) => void) {
  const [resume, setResume] = useState<SavedSession | null>(null)
  const [checked, setChecked] = useState(false)
  useEffect(() => {
    void sessionStore()
      .then((s) => s.forEvent(event.id))
      .then((saved) => {
        if (saved) {
          setResume(saved)
          open(saved.id)
        } else if (event.mode === 'select') {
          // Manual select has nothing to wait for: the event opens straight on the empty collage.
          // Only on opening; after a Quit the start screen is back, so the operator can leave.
          open(newSessionId())
        }
      })
      .finally(() => setChecked(true))
  }, [event.id, event.mode])
  return { resume, checked }
}

/** The event: the camera's live view, and a session when a guest touches start. */
function Booth({ event }: { event: EventConfig }) {
  const insets = useSafeAreaInsets()
  const k = useKiosk()
  const camera = useRef<CameraView>(null)
  const area = useRef<React.ComponentRef<typeof View>>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  // The picture size comes from what the camera reports, is tested while idle, and changes if captures keep failing.
  const cam = useCameraPlan(camera, area, event.camera, sessionId === null)
  const [note, setNote] = useState('')
  const outbox = useOutbox()
  const { resume, checked } = useResume(event, setSessionId)
  return (
    <View
      className="flex-1 bg-mirror"
      style={{ paddingTop: insets.top + k.gutter, paddingBottom: insets.bottom + k.gutter, paddingHorizontal: k.gutter }}
    >
      {/* The camera stays mounted for the whole event: restarting it between guests is slow. */}
      <View ref={area} collapsable={false} className="flex-1 rounded-2xl overflow-hidden border border-line">
        <CameraView ref={camera} style={{ flex: 1 }} facing={event.camera}
          ratio={cam.choice?.ratio}
          pictureSize={cam.choice?.size}
          onCameraReady={cam.onReady}
          active={cam.previewActive}
          mirror={event.camera === 'front'}
          animateShutter={false}
        />
        {sessionId ? (
          <SessionOverlay
            key={sessionId}
            event={event}
            capture={cam.capture}
            hideHeaderWhileCapturing={cam.screen}
            sessionId={sessionId}
            resume={resume?.id === sessionId ? resume : undefined}
            notice={note}
            onEnded={(n) => {
              setNote(n)
              // Manual select goes on to a fresh, empty collage after each send; only a quit leaves.
              setSessionId(event.mode === 'select' && n ? newSessionId() : null)
            }}
          />
        ) : null}
      </View>

      {sessionId || !checked ? null : (
        <StartScreen
          event={event}
          outbox={outbox}
          note={note}
          onNote={setNote}
          onStart={() => {
            setNote('')
            setSessionId(newSessionId())
          }}
        />
      )}
    </View>
  )
}

/** A saved session, ready to be picked up again. */
const restored = (resume: SavedSession | undefined) =>
  resume ? { session: restoreSession(resume.session), sizes: resume.sizes } : undefined

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e))

function SessionOverlay({
  event,
  capture,
  hideHeaderWhileCapturing,
  sessionId,
  resume,
  notice,
  onEnded,
}: {
  event: EventConfig
  /** Takes one picture; rejects when it fails. */
  capture: () => Promise<Shot>
  /** The picture is taken from the screen, so nothing of ours may be over the camera while it is. */
  hideHeaderWhileCapturing: boolean
  sessionId: string
  resume?: SavedSession
  /** What the last guest was told (manual select goes straight on to the next collage); shown for a few seconds. */
  notice: string
  /** `note`: what to tell the next guest ('' after a quit). */
  onEnded: (note: string) => void
}) {
  const k = useKiosk()
  const { session, dispatch, sizes, pick } = useSession(event, capture, sessionId, restored(resume))
  const [picking, setPicking] = useState(false)
  const shownNotice = useNotice(event.mode === 'select' ? notice : '')
  const [email, setEmail] = useState(resume?.email ?? '')
  const template = event.template!
  const [review, reviewDispatch] = useReducer(reduceReview, null, () => resume?.review ?? initReview(template.frames, [], { w: template.width, h: template.height }))
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState('')

  usePlacedPhotos(session, sizes, event.mode, !!resume, reviewDispatch)

  // A guest's own photo, from Photos or Drive/files, for a frame (new, or replacing one).
  const select = async (frame: number, source: PhotoSource) => {
    if (picking) return
    setPicking(true)
    setSendError('')
    try {
      const shot = await pickPhoto(source)
      if (shot) pick(frame, shot)
    } catch (e) {
      setSendError(`Could not use that photo: ${messageOf(e)}`)
    } finally {
      setPicking(false)
    }
  }

  const send = async (to: string) => {
    setSending(true)
    setSendError('')
    try {
      const file = await renderForOutbox(review, template.file, sessionId)
      const outcome = await enqueueAndSend({
        id: sessionId,
        to,
        accountId: event.accountId!,
        subject: event.subject,
        body: event.body,
        file,
      })
      // A failure is the operator's to see in the outbox; the guest is only told it's saved.
      note.current = outcome === 'sent' ? `✔ Sent to ${to}` : '⏳ Saved. It will be sent when the booth is connected.'
      dispatch({ type: 'finish' })
    } catch (e) {
      setSendError(`Could not save the picture: ${messageOf(e)}`)
      setSending(false)
    }
  }
  useSavedSession({ sessionId, eventId: event.id, session, sizes, review, email })
  const note = useEnded(session.phase, onEnded)

  return (
    <View className="absolute inset-0 justify-end">
      {session.phase === 'countdown' ? <Countdown k={k} remaining={session.remaining} /> : null}

      <ShownPhoto k={k} session={session} />

      {session.phase === 'review' ? (
        <ReviewPanel
          review={review}
          dispatch={reviewDispatch}
          templateUri={template.file}
          onRetake={(i) => dispatch({ type: 'retake', frame: i })}
          onSelect={(i, source) => void select(i, source)}
          mode={event.mode}
          email={email}
          onEmail={setEmail}
          onSend={send}
          sending={sending}
          error={sendError}
        />
      ) : null}

      <Shutter k={k} phase={session.phase} onShutter={() => dispatch({ type: 'shutter' })} />

      {session.phase === 'capturing' && hideHeaderWhileCapturing ? null : (
        <SessionHeader k={k} session={session} onQuit={() => dispatch({ type: 'askQuit' })} />
      )}

      <Notice k={k} text={session.phase === 'review' ? shownNotice : ''} />

      {session.confirmingQuit ? (
        <QuitDialog k={k} onKeepGoing={() => dispatch({ type: 'keepGoing' })} onQuit={() => dispatch({ type: 'quit' })} />
      ) : null}
    </View>
  )
}
