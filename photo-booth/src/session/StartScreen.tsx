/** Between guests: what the event does, and the button that starts a session. */
import { router } from 'expo-router'
import { Pressable, Text } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import type { OutboxItem, OutboxSummary } from 'photo-core'
import type { EventConfig } from '../events/config.ts'
import { useKiosk } from '../kiosk/kiosk.ts'

const HOLD_TO_EXIT_MS = 3000

/** "2 photos · 5s timer" */
function about({ template, mode, countdownSeconds }: EventConfig) {
  const frames = template?.frames.length ?? 0
  const how = { countdown: `${countdownSeconds}s timer`, select: 'choose your own photos', manual: 'tap to take each photo' }
  return `${frames} photo${frames === 1 ? '' : 's'} · ${how[mode]}`
}

/** The waiting and stuck emails, for the operator; nothing while there are none. */
function OutboxButton({ outbox, onPress }: { outbox: { items: OutboxItem[]; summary: OutboxSummary }; onPress: () => void }) {
  const insets = useSafeAreaInsets()
  const k = useKiosk()
  if (!outbox.items.length) return null
  const { waiting, needsAttention } = outbox.summary
  return (
    <Pressable
      accessibilityLabel="Outbox (hold for 3 seconds)"
      delayLongPress={HOLD_TO_EXIT_MS}
      onLongPress={() => router.push('/outbox')}
      onPress={onPress}
      style={{ minHeight: k.target, position: 'absolute', top: insets.top + k.gutter + 8, right: k.gutter + 8 }}
      className="items-center justify-center rounded-full bg-black/60 px-4"
    >
      <Text className={needsAttention ? 'text-warn' : 'text-ink'} style={{ fontSize: k.text * 0.8 }}>
        {`✉ ${waiting + needsAttention}${needsAttention ? `  ⚠ ${needsAttention}` : ''}`}
      </Text>
    </Pressable>
  )
}

export function StartScreen({
  event,
  outbox,
  note,
  onNote,
  onStart,
}: {
  event: EventConfig
  outbox: { items: OutboxItem[]; summary: OutboxSummary }
  note: string
  onNote: (note: string) => void
  onStart: () => void
}) {
  const insets = useSafeAreaInsets()
  const k = useKiosk()
  return (
    <>
      <Pressable
        accessibilityLabel="Settings (hold for 3 seconds)"
        delayLongPress={HOLD_TO_EXIT_MS}
        onLongPress={() => router.back()}
        onPress={() => onNote('Hold ⚙ for 3 seconds to leave the event.')}
        style={{ width: k.target, height: k.target, position: 'absolute', top: insets.top + k.gutter + 8, left: k.gutter + 8 }}
        className="items-center justify-center rounded-full bg-black/60"
      >
        <Text className="text-ink" style={{ fontSize: k.text }}>⚙</Text>
      </Pressable>
      <OutboxButton outbox={outbox} onPress={() => onNote('Hold ✉ for 3 seconds to open the outbox.')} />
      <Text className="text-ink text-center mt-3" style={{ fontSize: k.text }}>{about(event)}</Text>
      <Text className="text-muted text-center mb-3" style={{ fontSize: k.text * 0.8 }}>{note || ' '}</Text>
      <Pressable
        accessibilityRole="button"
        onPress={onStart}
        className="rounded-2xl bg-accent items-center justify-center active:opacity-80"
        style={{ height: k.primary }}
      >
        <Text className="text-white font-bold" style={{ fontSize: k.title }}>TOUCH TO START</Text>
      </Pressable>
    </>
  )
}
