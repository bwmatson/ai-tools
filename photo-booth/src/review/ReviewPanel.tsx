import { useState } from 'react'
import { KeyboardAvoidingView, Pressable, Text, TextInput, View } from 'react-native'
import { isEmail } from '../mail/account.ts'
import { useKiosk } from '../kiosk/kiosk.ts'
import { FrameView } from './FrameView.tsx'
import type { ReviewAction, ReviewState } from './state.ts'

const QUICK = ['@gmail.com', '@yahoo.com', '.com']

/**
 * Review (guests): the photos in the template, to adjust, swap and retake, and
 * the address to send to. Quitting is the header's ✕, always reachable.
 */
export function ReviewPanel({
  review,
  dispatch,
  templateUri,
  onRetake,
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
  const valid = isEmail(email)

  return (
    // The keyboard pushes everything up, so the address being typed stays in view.
    <KeyboardAvoidingView behavior="padding" className="absolute inset-0 bg-mirror items-center" style={{ paddingTop: k.target + 24, paddingHorizontal: k.gutter }}>
      <View
        className="flex-1 w-full items-center justify-center"
        onLayout={(e) => setArea({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
      >
        {width > 0 ? <FrameView review={review} dispatch={dispatch} templateUri={templateUri} width={width} onTap={onTap} /> : null}
      </View>

      <View className="flex-row mt-2" style={{ gap: 12 }}>
        <Pressable
          accessibilityRole="button"
          disabled={selected < 0}
          onPress={() => onRetake(selected)}
          className="rounded-xl bg-panel border border-line px-5 items-center justify-center"
          style={{ minHeight: k.target }}
        >
          <Text className="text-ink" style={{ fontSize: k.text }}>↺ Retake</Text>
        </Pressable>
        <Pressable
          accessibilityRole="button"
          disabled={selected < 0 || review.frames.length < 2}
          onPress={() => setSwapFrom(swapFrom ? null : review.selectedId)}
          className={`rounded-xl border px-5 items-center justify-center ${swapFrom ? 'bg-accent border-accent' : 'bg-panel border-line'}`}
          style={{ minHeight: k.target }}
        >
          <Text className="text-ink" style={{ fontSize: k.text }}>{swapFrom ? 'Tap a photo…' : '⇄ Swap'}</Text>
        </Pressable>
        <Pressable
          accessibilityRole="button"
          disabled={selected < 0}
          onPress={() => dispatch({ type: 'fit', id: review.selectedId! })}
          className="rounded-xl bg-panel border border-line px-5 items-center justify-center"
          style={{ minHeight: k.target }}
        >
          <Text className="text-ink" style={{ fontSize: k.text }}>Fit</Text>
        </Pressable>
      </View>
      <Text className="text-muted text-center mt-1" style={{ fontSize: k.text * 0.7 }}>
        Drag to move · pinch to zoom · hold and drag, or Swap, to trade photos
      </Text>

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
      {error ? <Text className="text-warn mt-1" style={{ fontSize: k.text * 0.8 }}>{error}</Text> : null}
      <Pressable
        accessibilityRole="button"
        disabled={!valid || sending}
        onPress={() => onSend(email.trim())}
        className={`rounded-2xl bg-accent items-center justify-center w-full mt-2 ${!valid || sending ? 'opacity-40' : ''}`}
        style={{ height: k.primary }}
      >
        <Text className="text-white font-bold" style={{ fontSize: k.title }}>{sending ? 'SENDING…' : 'SEND'}</Text>
      </Pressable>
    </KeyboardAvoidingView>
  )
}
