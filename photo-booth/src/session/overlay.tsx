/** What lies over the camera while a session runs. */
import { Image } from 'expo-image'
import { Pressable, Text, View } from 'react-native'
import type { useKiosk } from '../kiosk/kiosk.ts'
import type { Phase, Session } from './machine.ts'

type Kiosk = ReturnType<typeof useKiosk>

export function Countdown({ k, remaining }: { k: Kiosk; remaining: number }) {
  return (
    <View className="items-center flex-1 justify-center">
      <Text className="text-white font-bold" style={{ fontSize: k.countdown }} testID="countdown">{remaining}</Text>
    </View>
  )
}

/** The photo just taken, while it is on show. */
export function ShownPhoto({ k, session }: { k: Kiosk; session: Session }) {
  const uri = session.photos[session.index]
  if (session.phase !== 'showing' || !uri) return null
  return (
    <View className="absolute inset-0 bg-mirror" style={{ paddingTop: k.target + 24 }}>
      <Image source={{ uri }} style={{ flex: 1 }} contentFit="contain" />
      {session.retake === null ? (
        <Text className="text-ink text-center p-3" style={{ fontSize: k.text }}>
          {session.index + 1 < session.total ? `Next photo in ${session.remaining}…` : 'All done!'}
        </Text>
      ) : null}
    </View>
  )
}

const PROMPTS: Partial<Record<Phase, string>> = { waiting: 'Touch to take photo', countdown: 'Get ready!' }

export function Shutter({ k, phase, onShutter }: { k: Kiosk; phase: Phase; onShutter: () => void }) {
  return (
    <View className="p-3 items-center">
      {phase === 'waiting' ? (
        <Pressable
          accessibilityLabel="Take photo"
          onPress={onShutter}
          className="rounded-full bg-white items-center justify-center active:opacity-70"
          style={{ width: k.primary, height: k.primary }}
        />
      ) : null}
      <Text className="text-ink mt-2" style={{ fontSize: k.text }}>
        {PROMPTS[phase] ?? ' '}
      </Text>
    </View>
  )
}

export function SessionHeader({ k, session, onQuit }: { k: Kiosk; session: Session; onQuit: () => void }) {
  return (
    <View className="absolute top-0 left-0 right-0 flex-row items-center justify-between p-3 bg-black/60">
      <Text className="text-ink font-semibold" style={{ fontSize: k.text }} testID="progress">
        {session.phase === 'review' ? 'Your photos' : `Photo ${session.index + 1} of ${session.total}`}
      </Text>
      <Pressable accessibilityLabel="Quit session" onPress={onQuit} style={{ minHeight: k.target }} className="px-4 justify-center">
        <Text className="text-muted" style={{ fontSize: k.text }}>✕ Quit</Text>
      </Pressable>
    </View>
  )
}

/** A passing word over the collage; nothing without any. */
export function Notice({ k, text }: { k: Kiosk; text: string }) {
  if (!text) return null
  return (
    <View pointerEvents="none" className="absolute left-0 right-0 items-center" style={{ top: k.target + 24 }}>
      <Text className="text-ink rounded-xl bg-accent px-4 py-2 overflow-hidden" style={{ fontSize: k.text }}>{text}</Text>
    </View>
  )
}

export function QuitDialog({ k, onKeepGoing, onQuit }: { k: Kiosk; onKeepGoing: () => void; onQuit: () => void }) {
  return (
    <View className="absolute inset-0 bg-black/80 items-center justify-center p-6">
      <View className="rounded-2xl bg-panel border border-line p-6 w-full">
        <Text className="text-ink font-semibold mb-2" style={{ fontSize: k.title }}>Quit this session?</Text>
        <Text className="text-muted mb-5" style={{ fontSize: k.text }}>These photos won't be sent.</Text>
        <Pressable onPress={onKeepGoing} className="rounded-xl bg-accent items-center justify-center mb-3" style={{ minHeight: k.target }}>
          <Text className="text-white font-semibold" style={{ fontSize: k.text }}>Keep going</Text>
        </Pressable>
        <Pressable
          onPress={onQuit}
          className="rounded-xl border border-red-900 items-center justify-center"
          style={{ minHeight: k.target }}
        >
          <Text className="text-red-400" style={{ fontSize: k.text }}>Quit</Text>
        </Pressable>
      </View>
    </View>
  )
}
