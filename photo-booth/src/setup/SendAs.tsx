import { Pressable, Text, View } from 'react-native'
import type { Account } from '../mail/account.ts'
import { Button } from '../ui/controls.tsx'

/** Setup's SEND AS: the saved accounts as a radio list, each with its masked password and Edit. */
export function SendAs({
  accounts,
  selectedId,
  onSelect,
  onEdit,
  onAdd,
}: {
  accounts: Account[]
  selectedId: string | null
  onSelect: (id: string) => void
  onEdit: (a: Account) => void
  onAdd: () => void
}) {
  return (
    <View>
      {accounts.length === 0 ? (
        <Text className="text-muted text-base mb-3">No sending account yet. Add the email account guests’ photos are sent from.</Text>
      ) : (
        <View className="rounded-xl border border-line overflow-hidden mb-3">
          {accounts.map((a, i) => {
            const on = a.id === selectedId
            return (
              <Pressable
                key={a.id}
                accessibilityRole="radio"
                accessibilityState={{ selected: on }}
                onPress={() => onSelect(a.id)}
                className={`flex-row items-center px-3 py-2 min-h-14 ${on ? 'bg-accent/20' : 'bg-panel'} ${i ? 'border-t border-line' : ''}`}
              >
                <Text className={`text-xl mr-3 ${on ? 'text-accent' : 'text-muted'}`}>{on ? '◉' : '○'}</Text>
                <View className="flex-1">
                  <Text className="text-ink text-base">{a.address}</Text>
                  <Text className="text-muted text-sm">
                    {a.name} · password ••••••••
                  </Text>
                </View>
                <Button label="Edit" variant="quiet" onPress={() => onEdit(a)} />
              </Pressable>
            )
          })}
        </View>
      )}
      <Button label="+ Add account" onPress={onAdd} />
    </View>
  )
}
