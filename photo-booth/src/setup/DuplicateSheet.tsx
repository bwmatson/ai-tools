import { useState } from 'react'
import { KeyboardAvoidingView, Modal, Pressable, Text, View } from 'react-native'
import { copyName, type EventConfig } from '../events/config.ts'
import { Button, Field } from '../ui/controls.tsx'

function describe(e: EventConfig): string {
  const parts = [
    e.template ? `template (${e.template.frames.length} frames)` : null,
    `${e.camera} camera`,
    e.mode === 'countdown' ? `countdown ${e.countdownSeconds}s` : 'manual',
    `show ${e.showSeconds}s`,
    e.accountId ? 'sending account' : null,
    'subject and message',
  ]
  return parts.filter(Boolean).join(', ')
}

/** Copies an event under a new name; the copy opens in Setup ready to change. */
export function DuplicateSheet({
  source,
  takenNames,
  onCancel,
  onDuplicate,
}: {
  source: EventConfig
  takenNames: string[]
  onCancel: () => void
  onDuplicate: (name: string) => Promise<void>
}) {
  const [name, setName] = useState(() => copyName(source.name, takenNames))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const taken = takenNames.some((t) => t.trim().toLowerCase() === name.trim().toLowerCase())

  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      await onDuplicate(name.trim())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not duplicate the event.')
      setBusy(false)
    }
  }

  return (
    <Modal transparent animationType="fade" visible onRequestClose={onCancel}>
      <KeyboardAvoidingView behavior="padding" className="flex-1 bg-black/70 justify-center px-5">
        <View className="rounded-2xl bg-panel border border-line p-5">
          <View className="flex-row justify-between items-center mb-3">
            <Text className="text-ink text-xl font-semibold">Duplicate event</Text>
            <Pressable accessibilityLabel="Close" onPress={onCancel} className="w-11 h-11 items-center justify-center">
              <Text className="text-muted text-xl">✕</Text>
            </Pressable>
          </View>
          <Text className="text-muted text-base mb-3">From: {source.name}</Text>
          <Field label="New name" value={name} onChangeText={setName} autoFocus selectTextOnFocus />
          {taken ? <Text className="text-red-400 mb-2">An event already has that name.</Text> : null}
          <Text className="text-muted text-sm mb-4">Copies: {describe(source)}.</Text>
          {error ? <Text className="text-red-400 mb-2">{error}</Text> : null}
          <Button label="Duplicate & edit" variant="primary" disabled={busy || taken || !name.trim()} onPress={submit} />
        </View>
      </KeyboardAvoidingView>
    </Modal>
  )
}
