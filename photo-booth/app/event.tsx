import { CameraView } from 'expo-camera'
import { Image } from 'expo-image'
import { router, useLocalSearchParams } from 'expo-router'
import { useEffect, useReducer, useRef, useState } from 'react'
import { Pressable, Text, View } from 'react-native'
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
import { initReview, photosToPlace, reduceReview } from '../src/review/state.ts'
import { restoreSession } from '../src/session/machine.ts'
import { sessionStore } from '../src/session/sessionStore.ts'
import type { SavedSession } from '../src/session/store.ts'
import { useSession } from '../src/session/useSession.ts'

const HOLD_TO_EXIT_MS = 3000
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
  // A session left unfinished (the app was closed or the device restarted) is picked up where it was.
  const [resume, setResume] = useState<SavedSession | null>(null)
  const [checked, setChecked] = useState(false)
  useEffect(() => {
    void sessionStore()
      .then((s) => s.forEvent(event.id))
      .then((saved) => {
        if (saved) {
          setResume(saved)
          setSessionId(saved.id)
        } else if (event.mode === 'select') {
          // Manual select has nothing to wait for: the event opens straight on the empty collage.
          // Only on opening; after a Quit the start screen is back, so the operator can leave.
          setSessionId(newSessionId())
        }
      })
      .finally(() => setChecked(true))
  }, [event.id, event.mode])
  const frames = event.template?.frames.length ?? 0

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
        <>
          <Pressable
            accessibilityLabel="Settings (hold for 3 seconds)"
            delayLongPress={HOLD_TO_EXIT_MS}
            onLongPress={() => router.back()}
            onPress={() => setNote('Hold ⚙ for 3 seconds to leave the event.')}
            style={{ width: k.target, height: k.target, position: 'absolute', top: insets.top + k.gutter + 8, left: k.gutter + 8 }}
            className="items-center justify-center rounded-full bg-black/60"
          >
            <Text className="text-ink" style={{ fontSize: k.text }}>⚙</Text>
          </Pressable>
          {outbox.items.length ? (
          <Pressable
            accessibilityLabel="Outbox (hold for 3 seconds)"
            delayLongPress={HOLD_TO_EXIT_MS}
            onLongPress={() => router.push('/outbox')}
            onPress={() => setNote('Hold ✉ for 3 seconds to open the outbox.')}
            style={{ minHeight: k.target, position: 'absolute', top: insets.top + k.gutter + 8, right: k.gutter + 8 }}
            className="items-center justify-center rounded-full bg-black/60 px-4"
          >
            <Text className={outbox.summary.needsAttention ? 'text-warn' : 'text-ink'} style={{ fontSize: k.text * 0.8 }}>
              {`✉ ${outbox.summary.waiting + outbox.summary.needsAttention}${outbox.summary.needsAttention ? `  ⚠ ${outbox.summary.needsAttention}` : ''}`}
            </Text>
          </Pressable>
          ) : null}
          <Text className="text-ink text-center mt-3" style={{ fontSize: k.text }}>
            {`${frames} photo${frames === 1 ? '' : 's'} · ${event.mode === 'countdown' ? `${event.countdownSeconds}s timer` : event.mode === 'select' ? 'choose your own photos' : 'tap to take each photo'}`}
          </Text>
          <Text className="text-muted text-center mb-3" style={{ fontSize: k.text * 0.8 }}>{note || ' '}</Text>
          <Pressable
            accessibilityRole="button"
            onPress={() => {
              setNote('')
              setSessionId(newSessionId())
            }}
            className="rounded-2xl bg-accent items-center justify-center active:opacity-80"
            style={{ height: k.primary }}
          >
            <Text className="text-white font-bold" style={{ fontSize: k.title }}>TOUCH TO START</Text>
          </Pressable>
        </>
      )}
    </View>
  )
}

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
  const restored = resume ? { session: restoreSession(resume.session), sizes: resume.sizes } : undefined
  const { session, dispatch, sizes, pick } = useSession(event, capture, sessionId, restored)
  const [picking, setPicking] = useState(false)
  const [shownNotice, setShownNotice] = useState(event.mode === 'select' ? notice : '')
  useEffect(() => {
    if (!shownNotice) return
    const t = setTimeout(() => setShownNotice(''), 4000)
    return () => clearTimeout(t)
  }, [shownNotice])
  const [email, setEmail] = useState(resume?.email ?? '')
  const template = event.template!
  const [review, reviewDispatch] = useReducer(reduceReview, null, () => resume?.review ?? initReview(template.frames, [], { w: template.width, h: template.height }))
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState('')

  // Each photo the session holds goes into its frame: the first time at review, and again after a retake replaces one.
  // Only a photo that is new or retaken is placed: comparing with the frames would undo a swap.
  const placed = useRef<(string | null)[]>(resume ? session.photos : [])
  useEffect(() => {
    for (const { index, photo } of photosToPlace(session.photos, sizes, placed.current)) {
      // In manual select, filling an empty frame moves the selection to the next empty one.
      const wasEmpty = !placed.current[index]
      placed.current[index] = photo.uri
      reviewDispatch({ type: 'retaken', index, photo, advance: event.mode === 'select' && wasEmpty })
    }
  }, [session.photos, sizes, event.mode])

  // A guest's own photo, from Photos or Drive/files, for a frame (new, or replacing one).
  const select = async (frame: number, source: PhotoSource) => {
    if (picking) return
    setPicking(true)
    setSendError('')
    try {
      const shot = await pickPhoto(source)
      if (shot) pick(frame, shot)
    } catch (e) {
      setSendError(`Could not use that photo: ${e instanceof Error ? e.message : String(e)}`)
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
      setSendError(`Could not save the picture: ${e instanceof Error ? e.message : String(e)}`)
      setSending(false)
    }
  }
  // Saved after every change (a moment later, so a burst of drags is one write), and forgotten when the session ends.
  useEffect(() => {
    if (session.phase === 'ended') {
      void sessionStore().then((s) => s.delete(sessionId))
      return
    }
    const t = setTimeout(() => {
      void sessionStore().then((s) => s.save({ id: sessionId, eventId: event.id, session, sizes, review, email }, Date.now()))
    }, 250)
    return () => clearTimeout(t)
  }, [session, sizes, review, email, sessionId, event.id])

  const note = useRef('')
  useEffect(() => {
    if (session.phase === 'ended') onEnded(note.current)
  }, [session.phase, onEnded])

  const quit = () => dispatch({ type: 'askQuit' })
  const shown = session.photos[session.index]

  return (
    <View className="absolute inset-0 justify-end">
      {session.phase === 'countdown' ? (
        <View className="items-center flex-1 justify-center">
          <Text className="text-white font-bold" style={{ fontSize: k.countdown }} testID="countdown">{session.remaining}</Text>
        </View>
      ) : null}

      {session.phase === 'showing' && shown ? (
        <View className="absolute inset-0 bg-mirror" style={{ paddingTop: k.target + 24 }}>
          <Image source={{ uri: shown }} style={{ flex: 1 }} contentFit="contain" />
          {session.retake === null ? (
            <Text className="text-ink text-center p-3" style={{ fontSize: k.text }}>
              {session.index + 1 < session.total ? `Next photo in ${session.remaining}…` : 'All done!'}
            </Text>
          ) : null}
        </View>
      ) : null}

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

      <View className="p-3 items-center">
        {session.phase === 'waiting' ? (
          <Pressable
            accessibilityLabel="Take photo"
            onPress={() => dispatch({ type: 'shutter' })}
            className="rounded-full bg-white items-center justify-center active:opacity-70"
            style={{ width: k.primary, height: k.primary }}
          />
        ) : null}
        <Text className="text-ink mt-2" style={{ fontSize: k.text }}>
          {session.phase === 'waiting' ? 'Touch to take photo' : session.phase === 'countdown' ? 'Get ready!' : ' '}
        </Text>
      </View>

      {session.phase === 'capturing' && hideHeaderWhileCapturing ? null : (
      <View className="absolute top-0 left-0 right-0 flex-row items-center justify-between p-3 bg-black/60">
        <Text className="text-ink font-semibold" style={{ fontSize: k.text }} testID="progress">
          {session.phase === 'review' ? 'Your photos' : `Photo ${session.index + 1} of ${session.total}`}
        </Text>
        <Pressable accessibilityLabel="Quit session" onPress={quit} style={{ minHeight: k.target }} className="px-4 justify-center">
          <Text className="text-muted" style={{ fontSize: k.text }}>✕ Quit</Text>
        </Pressable>
      </View>
      )}

      {shownNotice && session.phase === 'review' ? (
        <View pointerEvents="none" className="absolute left-0 right-0 items-center" style={{ top: k.target + 24 }}>
          <Text className="text-ink rounded-xl bg-accent px-4 py-2 overflow-hidden" style={{ fontSize: k.text }}>{shownNotice}</Text>
        </View>
      ) : null}

      {session.confirmingQuit ? (
        <View className="absolute inset-0 bg-black/80 items-center justify-center p-6">
          <View className="rounded-2xl bg-panel border border-line p-6 w-full">
            <Text className="text-ink font-semibold mb-2" style={{ fontSize: k.title }}>Quit this session?</Text>
            <Text className="text-muted mb-5" style={{ fontSize: k.text }}>These photos won't be sent.</Text>
            <Pressable onPress={() => dispatch({ type: 'keepGoing' })} className="rounded-xl bg-accent items-center justify-center mb-3" style={{ minHeight: k.target }}>
              <Text className="text-white font-semibold" style={{ fontSize: k.text }}>Keep going</Text>
            </Pressable>
            <Pressable
              onPress={() => dispatch({ type: 'quit' })}
              className="rounded-xl border border-red-900 items-center justify-center"
              style={{ minHeight: k.target }}
            >
              <Text className="text-red-400" style={{ fontSize: k.text }}>Quit</Text>
            </Pressable>
          </View>
        </View>
      ) : null}
    </View>
  )
}
