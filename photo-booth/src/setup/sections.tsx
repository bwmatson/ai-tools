/** Setup's sections that only read and change the settings being edited. */
import { router } from 'expo-router'
import { Text, View } from 'react-native'
import type { OutboxSummary } from 'photo-core'
import { SECONDS_MAX, SECONDS_MIN, type EventConfig, type EventSettings } from '../events/config.ts'
import { Button, Field, Section, Segmented, Stepper } from '../ui/controls.tsx'
import type { SetupAction, SetupForm } from './form.ts'

export type PatchSettings = (change: Extract<SetupAction, { type: 'patch' }>['patch']) => void

interface Props {
  settings: EventSettings
  patch: PatchSettings
}

/** The way to the outbox, while it holds anything. */
export function OutboxSection({ items, summary }: { items: number; summary: OutboxSummary }) {
  if (!items) return null
  return (
    <Section title="OUTBOX">
      <Button
        label={`Open outbox · ${summary.waiting} waiting${summary.needsAttention ? ` · ⚠ ${summary.needsAttention} need attention` : ''}`}
        onPress={() => router.push('/outbox')}
      />
    </Section>
  )
}

/** Whether saving these settings makes a second event, leaving the one they came from. */
function renamed(form: SetupForm, events: EventConfig[] | null) {
  const name = form.settings.name.trim()
  if (!form.selectedId || !name) return false
  return events?.find((e) => e.id === form.selectedId)?.name.toLowerCase() !== name.toLowerCase()
}

export function NameSection({ form, events, patch }: { form: SetupForm; events: EventConfig[] | null; patch: PatchSettings }) {
  return (
    <Section title="EVENT NAME">
      <Field
        value={form.settings.name}
        onChangeText={(name) => patch({ name })}
        placeholder="e.g. Smith Wedding"
        autoCapitalize="words"
      />
      {renamed(form, events) ? (
        <Text className="text-muted text-sm">A new name saves a new event; the original stays as it was.</Text>
      ) : null}
    </Section>
  )
}

export function CameraSection({ settings, patch, needsAccess, onAllow }: Props & { needsAccess: boolean; onAllow: () => void }) {
  return (
    <Section title="CAMERA">
      <Segmented
        value={settings.camera}
        onChange={(camera) => patch({ camera })}
        options={[
          { value: 'front', label: 'Front' },
          { value: 'back', label: 'Back' },
        ]}
      />
      {needsAccess ? (
        <View className="mt-3">
          <Button label="Allow camera access" onPress={onAllow} />
        </View>
      ) : null}
    </Section>
  )
}

export function CaptureSection({ settings, patch }: Props) {
  return (
    <Section title="CAPTURE MODE">
      <Segmented
        value={settings.mode}
        onChange={(mode) => patch({ mode })}
        options={[
          { value: 'countdown', label: 'Countdown' },
          { value: 'manual', label: 'Manual capture' },
          { value: 'select', label: 'Manual select' },
        ]}
      />
      <View className="mt-2">
        {settings.mode === 'countdown' || settings.mode === 'select' ? (
          <Stepper
            label={settings.mode === 'select' ? 'Countdown (for retakes)' : 'Countdown'}
            value={settings.countdownSeconds}
            min={SECONDS_MIN}
            max={SECONDS_MAX}
            suffix="s"
            onChange={(countdownSeconds) => patch({ countdownSeconds })}
          />
        ) : null}
        <Stepper
          label="Show photo for"
          value={settings.showSeconds}
          min={SECONDS_MIN}
          max={SECONDS_MAX}
          suffix="s"
          onChange={(showSeconds) => patch({ showSeconds })}
        />
      </View>
    </Section>
  )
}

export function EmailSection({ settings, patch }: Props) {
  return (
    <Section title="EMAIL">
      <Field label="Subject" value={settings.subject} onChangeText={(subject) => patch({ subject })} />
      <Field
        label="Message"
        value={settings.body}
        onChangeText={(body) => patch({ body })}
        multiline
        textAlignVertical="top"
        style={{ minHeight: 110 }}
      />
    </Section>
  )
}
