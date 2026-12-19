import { Pressable, Text, View } from 'react-native'
import type { EventConfig } from '../events/config.ts'
import type { Account } from '../mail/account.ts'

const date = (ms: number) => new Date(ms).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

function summary(e: EventConfig): string {
  const frames = e.template ? `${e.template.frames.length} frame${e.template.frames.length === 1 ? '' : 's'}` : 'no template'
  const mode = e.mode === 'countdown' ? `countdown ${e.countdownSeconds}s` : 'manual'
  return `${frames} · ${mode} · show ${e.showSeconds}s`
}

/** Previous events, most recently used first. Tapping one fills Setup from it. */
export function EventList({
  events,
  selectedId,
  onSelect,
  onDuplicate,
  onDelete,
  accounts,
}: {
  events: EventConfig[]
  /** For showing each event's sending address. */
  accounts: Account[]
  selectedId: string | null
  onSelect: (e: EventConfig) => void
  onDuplicate: (e: EventConfig) => void
  onDelete: (e: EventConfig) => void
}) {
  if (!events.length) {
    return <Text className="text-muted text-base">No saved events yet. Starting an event saves it here.</Text>
  }
  return (
    <View className="rounded-xl bg-panel border border-line overflow-hidden">
      {events.map((e, i) => {
        const on = e.id === selectedId
        return (
          <View key={e.id} className={`flex-row items-center ${i ? 'border-t border-line' : ''} ${on ? 'bg-accent/15' : ''}`}>
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ selected: on }}
              onPress={() => onSelect(e)}
              className="flex-1 py-3 pl-3 pr-1 active:opacity-70"
            >
              <View className="flex-row justify-between">
                <Text className={`text-base ${on ? 'text-accent font-semibold' : 'text-ink'}`} numberOfLines={1}>
                  {on ? '▶ ' : ''}
                  {e.name}
                </Text>
                <Text className="text-muted text-sm ml-2">{date(e.lastUsedAt)}</Text>
              </View>
              <Text className="text-muted text-sm mt-0.5" numberOfLines={1}>
                {summary(e)}
              </Text>
              <Text className="text-muted text-sm" numberOfLines={1}>
                {accounts.find((a) => a.id === e.accountId)?.address ?? 'no sending account'}
              </Text>
            </Pressable>
            <Pressable
              accessibilityLabel={`Duplicate ${e.name}`}
              onPress={() => onDuplicate(e)}
              className="w-12 h-14 items-center justify-center active:opacity-60"
            >
              <Text className="text-ink text-xl">⧉</Text>
            </Pressable>
            <Pressable
              accessibilityLabel={`Delete ${e.name}`}
              onPress={() => onDelete(e)}
              className="w-12 h-14 items-center justify-center active:opacity-60"
            >
              <Text className="text-red-400 text-lg">🗑</Text>
            </Pressable>
          </View>
        )
      })}
    </View>
  )
}
