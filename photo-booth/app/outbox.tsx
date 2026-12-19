import { router } from 'expo-router'
import { useState } from 'react'
import { Alert, ScrollView, Text, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { isEmail, type Account } from '../src/mail/account.ts'
import { accountStore } from '../src/mail/accountStore.ts'
import { correctAddress, deleteItem, retryAll } from '../src/outbox/runtime.ts'
import { useOutbox } from '../src/outbox/useOutbox.ts'
import { AccountSheet } from '../src/setup/AccountSheet.tsx'
import { Button, Field, Section } from '../src/ui/controls.tsx'
import type { OutboxItem } from 'photo-core'

const when = (ms: number) => new Date(ms).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })

const REASON: Record<string, string> = {
  AUTH: 'The login was refused.',
  RECIPIENT: 'The address was refused.',
  REJECTED: 'The server refused the message.',
  NETWORK: 'Could not reach the server.',
}

// Outbox (operator): what is waiting to send, and what needs attention. Opened from the event's ✉ with a 3-second hold.
export default function Outbox() {
  const insets = useSafeAreaInsets()
  const { items, summary, refresh } = useOutbox()
  const [editingAccount, setEditingAccount] = useState<Account | null>(null)
  const [editing, setEditing] = useState<{ id: string; to: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const attention = items.filter((i) => i.status === 'needs-attention')
  const waiting = items.filter((i) => i.status === 'waiting')
  const authByAccount = new Map<string, OutboxItem[]>()
  for (const i of attention) if (i.lastError?.kind === 'AUTH') authByAccount.set(i.accountId, [...(authByAccount.get(i.accountId) ?? []), i])
  const others = attention.filter((i) => i.lastError?.kind !== 'AUTH')

  const openAccount = async (id: string) => setEditingAccount(await (await accountStore()).get(id))

  const remove = (i: OutboxItem) =>
    Alert.alert(`Delete the email to ${i.to}?`, 'The picture is deleted too and will not be sent.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Delete', style: 'destructive', onPress: () => void deleteItem(i.id) },
    ])

  const retry = async () => {
    setBusy(true)
    try {
      await retryAll()
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className="flex-1 bg-mirror">
      <ScrollView contentContainerStyle={{ paddingTop: insets.top + 20, paddingBottom: insets.bottom + 32, paddingHorizontal: 20 }} keyboardShouldPersistTaps="handled">
        <View className="flex-row items-center justify-between mb-6">
          <Text className="text-ink text-3xl font-semibold">Outbox</Text>
          <Button label="✕ Close" variant="quiet" onPress={() => router.back()} />
        </View>

        {items.length === 0 ? <Text className="text-muted text-base">Nothing waiting. Every email has been sent.</Text> : null}

        {attention.length ? (
          <Section title={`⚠ NEEDS ATTENTION (${summary.needsAttention})`}>
            {[...authByAccount].map(([accountId, rows]) => (
              <View key={accountId} className="rounded-xl bg-panel border border-line p-3 mb-3">
                <Text className="text-ink text-base">{REASON.AUTH} {rows.length === 1 ? '1 email is' : `${rows.length} emails are`} held until the account's password is fixed.</Text>
                <Text className="text-muted text-sm mt-1">{rows[0]!.lastError?.message}</Text>
                <View className="mt-2">
                  <Button label="Fix account password" variant="primary" onPress={() => void openAccount(accountId)} />
                </View>
              </View>
            ))}
            {others.map((i) => (
              <View key={i.id} className="rounded-xl bg-panel border border-line p-3 mb-3">
                <Text className="text-ink text-base">to: {i.to}</Text>
                <Text className="text-warn text-sm mt-1">{REASON[i.lastError?.kind ?? 'RECIPIENT']} {i.lastError?.message}</Text>
                {editing?.id === i.id ? (
                  <View className="mt-2">
                    <Field value={editing.to} onChangeText={(to) => setEditing({ id: i.id, to })} autoCapitalize="none" keyboardType="email-address" />
                    <View className="flex-row" style={{ gap: 12 }}>
                      <Button
                        label="Save & send"
                        variant="primary"
                        disabled={!isEmail(editing.to)}
                        onPress={() => {
                          void correctAddress(i.id, editing.to)
                          setEditing(null)
                        }}
                      />
                      <Button label="Cancel" variant="quiet" onPress={() => setEditing(null)} />
                    </View>
                  </View>
                ) : (
                  <View className="flex-row mt-2" style={{ gap: 12 }}>
                    <Button label="Edit address" onPress={() => setEditing({ id: i.id, to: i.to })} />
                    <Button label="Delete" variant="danger" onPress={() => remove(i)} />
                  </View>
                )}
              </View>
            ))}
            <Button label={busy ? 'Retrying…' : 'Retry all'} disabled={busy} onPress={() => void retry()} />
          </Section>
        ) : null}

        {waiting.length ? (
          <Section title={`⏳ WAITING (${summary.waiting})`}>
            {waiting.map((i) => (
              <View key={i.id} className="rounded-xl bg-panel border border-line p-3 mb-2 flex-row items-center justify-between">
                <View className="flex-1">
                  <Text className="text-ink text-base">{i.to}</Text>
                  <Text className="text-muted text-sm">
                    {when(i.createdAt)}
                    {i.lastError ? ` · ${REASON[i.lastError.kind]} Trying again ${when(i.nextAttemptAt)}` : ''}
                  </Text>
                </View>
                <Button label="Delete" variant="quiet" onPress={() => remove(i)} />
              </View>
            ))}
          </Section>
        ) : null}
      </ScrollView>

      {editingAccount ? (
        <AccountSheet
          account={editingAccount}
          onClose={() => setEditingAccount(null)}
          onSaved={() => {
            setEditingAccount(null)
            refresh()
          }}
          onDeleted={() => setEditingAccount(null)}
        />
      ) : null}
    </View>
  )
}
