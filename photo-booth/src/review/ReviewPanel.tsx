import { useState } from 'react'
import { KeyboardAvoidingView, Pressable, Text, TextInput, View } from 'react-native'
import type { CaptureMode } from '../events/config.ts'
import { isEmail } from '../mail/account.ts'
import { useKiosk } from '../kiosk/kiosk.ts'
import { FrameView } from './FrameView.tsx'
import type { PhotoSource } from './pickPhoto.ts'
import type { ReviewAction, ReviewState } from './state.ts'

const QUICK = ['@gmail.com', '@yahoo.com', '.com']

type Kiosk = ReturnType<typeof useKiosk>

/** The two places a guest's own photo can come from. */
function SourceChoice({ k, onChoose, onCancel }: { k: Kiosk; onChoose: (source: PhotoSource) => void; onCancel: () => void }) {
  return (
    <View className="flex-row mt-2" style={{ gap: 12 }}>
      {([['photos', 'From Photos'], ['files', 'From files / Drive']] as const).map(([source, label]) => (
        <Pressable
          key={source}
          accessibilityRole="button"
          onPress={() => onChoose(source)}
          className="rounded-xl bg-accent px-5 items-center justify-center"
          style={{ minHeight: k.target }}
        >
          <Text className="text-white font-semibold" style={{ fontSize: k.text }}>{label}</Text>
        </Pressable>
      ))}
      <Pressable accessibilityRole="button" onPress={onCancel} className="rounded-xl bg-panel border border-line px-5 items-center justify-center" style={{ minHeight: k.target }}>
        <Text className="text-ink" style={{ fontSize: k.text }}>Cancel</Text>
      </Pressable>
    </View>
  )
}

/** One of the things to do with the selected frame. */
function Tool({
  k,
  label,
  disabled,
  onPress,
  className = 'rounded-xl bg-panel border border-line px-5 items-center justify-center',
}: {
  k: Kiosk
  label: string
  disabled: boolean
  onPress: () => void
  className?: string
}) {
  return (
    <Pressable
      accessibilityRole="button"
      disabled={disabled}
      onPress={onPress}
      className={className}
      style={{ minHeight: k.target }}
    >
      <Text className="text-ink" style={{ fontSize: k.text }}>{label}</Text>
    </Pressable>
  )
}

/** What can be done with the selected frame; nothing without one. */
function FrameTools({
  k,
  selected,
  selectedEmpty,
  count,
  swapping,
  onSelect,
  onRetake,
  onSwap,
  onFit,
}: {
  k: Kiosk
  /** The selected frame's index, or -1. */
  selected: number
  selectedEmpty: boolean
  count: number
  swapping: boolean
  onSelect: () => void
  onRetake: () => void
  onSwap: () => void
  onFit: () => void
}) {
  const none = selected < 0
  return (
    <View className="flex-row mt-2" style={{ gap: 12 }}>
      <Tool k={k} label="＋ Select" disabled={none} onPress={onSelect} />
      <Tool k={k} label={selectedEmpty ? '📷 Take photo' : '↺ Retake'} disabled={none} onPress={onRetake} />
      <Tool
        k={k}
        label={swapping ? 'Tap a photo…' : '⇄ Swap'}
        disabled={none || count < 2}
        onPress={onSwap}
        className={`rounded-xl border px-5 items-center justify-center ${swapping ? 'bg-accent border-accent' : 'bg-panel border-line'}`}
      />
      <Tool k={k} label="Fit" disabled={none || selectedEmpty} onPress={onFit} />
    </View>
  )
}

function SendButton({ k, disabled, sending, onPress }: { k: Kiosk; disabled: boolean; sending: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      disabled={disabled}
      onPress={onPress}
      className={`rounded-2xl bg-accent items-center justify-center w-full mt-2 ${disabled ? 'opacity-40' : ''}`}
      style={{ height: k.primary }}
    >
      <Text className="text-white font-bold" style={{ fontSize: k.title }}>{sending ? 'SENDING…' : 'SEND'}</Text>
    </Pressable>
  )
}

/** A few endings of an address, to save typing on a touch screen. */
function EmailEntry({ k, email, onEmail }: { k: Kiosk; email: string; onEmail: (v: string) => void }) {
  return (
    <>
      <TextInput
        value={email}
        onChangeText={onEmail}
        placeholder="Email to send to"
        placeholderTextColor="#5b6374"
        keyboardType="email-address"
        autoCapitalize="none"
        autoCorrect={false}
        className="w-full rounded-xl bg-panel border border-line px-4 text-ink mt-2"
        style={{ minHeight: k.target, fontSize: k.text }}
      />
      <View className="flex-row justify-center mt-1" style={{ gap: 8 }}>
        {QUICK.map((q) => (
          <Pressable
            key={q}
            onPress={() => onEmail(email.trim() + q)}
            className="rounded-lg bg-panel border border-line px-3 items-center justify-center"
            style={{ minHeight: k.target * 0.8 }}
          >
            <Text className="text-accent" style={{ fontSize: k.text * 0.8 }}>{q}</Text>
          </Pressable>
        ))}
      </View>
    </>
  )
}

/** What to do now: fill the empty frames (manual select), or how to adjust. */
function hint(mode: CaptureMode, empty: number, total: number) {
  if (mode !== 'select' || empty <= 0) return 'Drag to move · pinch to zoom · hold and drag, or Swap, to trade photos'
  return `${empty} of ${total} frame${empty === 1 ? '' : 's'} still need a photo`
}

/**
 * Review (guests): the photos in the template, to adjust, swap, retake or
 * replace with one from Photos or Drive/files, and the address to send to.
 * Quitting is the header's ✕, always reachable. In manual select a frame can
 * still be empty, and SEND waits until none is.
 */
export function ReviewPanel({
  review,
  dispatch,
  templateUri,
  onRetake,
  onSelect,
  mode,
  email,
  onEmail,
  onSend,
  sending,
  error,
}: {
  review: ReviewState
  dispatch: (a: ReviewAction) => void
  templateUri: string
  onRetake: (index: number) => void
  /** The guest chose a photo for frame `index` from Photos or Drive/files. */
  onSelect: (index: number, source: PhotoSource) => void
  mode: CaptureMode
  /** The address typed so far; held by the caller so a saved session keeps it. */
  email: string
  onEmail: (v: string) => void
  onSend: (email: string) => void
  sending: boolean
  error: string
}) {
  const k = useKiosk()
  // The picture takes whatever space the controls leave, keeping the template's shape.
  const [area, setArea] = useState({ w: 0, h: 0 })
  const selected = review.frames.findIndex((f) => f.id === review.selectedId)
  // Swap without dragging: press Swap, then tap the frame to trade with.
  const [swapFrom, setSwapFrom] = useState<string | null>(null)
  const onTap = (id: string) => {
    if (swapFrom && id !== swapFrom) dispatch({ type: 'swap', a: swapFrom, b: id })
    setSwapFrom(null)
  }

  const width = Math.max(0, Math.min(area.w, area.h * (review.tpl.w / review.tpl.h)))
  const empty = review.frames.filter((f) => !f.photoId).length
  const valid = isEmail(email) && empty === 0
  // Select opens its two choices in place of the buttons.
  const [choosing, setChoosing] = useState(false)
  const selectedEmpty = selected >= 0 && !review.frames[selected]!.photoId

  return (
    // The keyboard pushes everything up, so the address being typed stays in view.
    <KeyboardAvoidingView behavior="padding" className="absolute inset-0 bg-mirror items-center" style={{ paddingTop: k.target + 24, paddingHorizontal: k.gutter }}>
      <View
        className="flex-1 w-full items-center justify-center"
        onLayout={(e) => setArea({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
      >
        {width > 0 ? <FrameView review={review} dispatch={dispatch} templateUri={templateUri} width={width} onTap={onTap} /> : null}
      </View>

      {choosing ? (
        <SourceChoice
          k={k}
          onChoose={(source) => {
            setChoosing(false)
            onSelect(selected, source)
          }}
          onCancel={() => setChoosing(false)}
        />
      ) : (
        <FrameTools
          k={k}
          selected={selected}
          selectedEmpty={selectedEmpty}
          count={review.frames.length}
          swapping={!!swapFrom}
          onSelect={() => setChoosing(true)}
          onRetake={() => onRetake(selected)}
          onSwap={() => setSwapFrom(swapFrom ? null : review.selectedId)}
          onFit={() => dispatch({ type: 'fit', id: review.selectedId! })}
        />
      )}
      <Text className="text-muted text-center mt-1" style={{ fontSize: k.text * 0.7 }}>
        {hint(mode, empty, review.frames.length)}
      </Text>

      <EmailEntry k={k} email={email} onEmail={onEmail} />
      {error ? <Text className="text-warn mt-1" style={{ fontSize: k.text * 0.8 }}>{error}</Text> : null}
      <SendButton k={k} disabled={!valid || sending} sending={sending} onPress={() => onSend(email.trim())} />
    </KeyboardAvoidingView>
  )
}
