import { useCameraPermissions } from 'expo-camera'
import { router, useFocusEffect } from 'expo-router'
import { useCallback, useReducer, useRef, useState } from 'react'
import { Alert, KeyboardAvoidingView, ScrollView, Text, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { SECONDS_MAX, SECONDS_MIN, startProblem, type EventConfig, type StartProblem } from '../src/events/config.ts'
import { eventStore } from '../src/events/eventStore.ts'
import type { Account } from '../src/mail/account.ts'
import { accountStore } from '../src/mail/accountStore.ts'
import { AccountSheet } from '../src/setup/AccountSheet.tsx'
import { DuplicateSheet } from '../src/setup/DuplicateSheet.tsx'
import { EventList } from '../src/setup/EventList.tsx'
import { initialForm, reduceForm } from '../src/setup/form.ts'
import { SendAs } from '../src/setup/SendAs.tsx'
import { requestNotificationPermission } from '../src/outbox/notify.ts'
import { sessionStore } from '../src/session/sessionStore.ts'
import { useOutbox } from '../src/outbox/useOutbox.ts'
import { TemplateCard, type TemplateStatus } from '../src/setup/TemplateCard.tsx'
import { loadTemplate, pickFromFiles, pickFromPhotos, TemplateError, type Picked } from '../src/template/load.ts'
import { Button, Field, Section, Segmented, Stepper } from '../src/ui/controls.tsx'
import { EnsureVisibleContext, useKeyboardScroll } from '../src/ui/keyboardScroll.tsx'

const PROBLEMS: Record<StartProblem, string> = {
  name: 'Give the event a name.',
  template: 'Choose a template.',
  frames: 'No frames were found in this template. Choose a PNG with transparent windows.',
  account: 'Choose the account to send from.',
}

// Setup (operator): pick or duplicate a saved event, or set up a new one, then start it.
export default function Setup() {
  const insets = useSafeAreaInsets()
  const [events, setEvents] = useState<EventConfig[] | null>(null)
  const [form, dispatch] = useReducer(reduceForm, null, () => initialForm(null))
  const [templateStatus, setTemplateStatus] = useState<TemplateStatus>({ kind: 'idle' })
  const [duplicating, setDuplicating] = useState<EventConfig | null>(null)
  const [accounts, setAccounts] = useState<Account[]>([])
  // The account being edited: an account, 'new', or null when the sheet is closed.
  const [editing, setEditing] = useState<Account | 'new' | null>(null)
  const [starting, setStarting] = useState(false)
  const [camera, requestCamera] = useCameraPermissions()
  const opened = useRef(false)
  const outbox = useOutbox()
  const s = form.settings

  const reload = useCallback(async () => {
    const [list, accs] = await Promise.all([(await eventStore()).list(), (await accountStore()).list()])
    setAccounts(accs)
    setEvents(list)
    // On first open, fill the form from the last event used.
    if (!opened.current) {
      opened.current = true
      if (list[0]) dispatch({ type: 'select', event: list[0] })
      // The app was closed with a guest session unfinished (a restart, a reboot): go straight back to it.
      const unfinished = await (await sessionStore()).latestEventId()
      if (unfinished && list.some((e) => e.id === unfinished)) router.push({ pathname: '/event', params: { id: unfinished } })
    }
    return list
  }, [])

  useFocusEffect(
    useCallback(() => {
      reload().catch((e) => Alert.alert('Could not load saved events', String(e)))
    }, [reload]),
  )

  const choose = async (pick: () => Promise<Picked | null>) => {
    try {
      const picked = await pick()
      if (!picked) return
      setTemplateStatus({ kind: 'loading' })
      dispatch({ type: 'template', template: await loadTemplate(picked) })
      setTemplateStatus({ kind: 'idle' })
    } catch (e) {
      setTemplateStatus({
        kind: 'error',
        message: e instanceof TemplateError ? e.message : `That template could not be opened (${String(e)}).`,
      })
    }
  }

  const remove = (e: EventConfig) =>
    Alert.alert(`Delete “${e.name}”?`, 'Its settings and its copy of the template are deleted.', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Delete',
        style: 'destructive',
        onPress: async () => {
          await (await eventStore()).delete(e.id)
          const list = await reload()
          if (form.selectedId === e.id) dispatch({ type: 'new', lastUsed: list[0] ?? null })
        },
      },
    ])

  const duplicate = async (name: string) => {
    const copy = await (await eventStore()).duplicate(duplicating!.id, name, Date.now())
    setDuplicating(null)
    await reload()
    dispatch({ type: 'select', event: copy })
  }

  const reloadAccounts = async () => setAccounts(await (await accountStore()).list())

  const accountSaved = async (a: Account) => {
    // A new account becomes this event's; an edited one doesn't change which is chosen.
    if (editing === 'new' || !s.accountId) dispatch({ type: 'patch', patch: { accountId: a.id } })
    setEditing(null)
    await reloadAccounts()
  }

  const accountDeleted = async (id: string) => {
    setEditing(null)
    await reloadAccounts()
    if (s.accountId === id) dispatch({ type: 'patch', patch: { accountId: null } })
  }

  const problem = startProblem(
    s,
    accounts.map((a) => a.id),
  )
  const start = async () => {
    if (problem) return
    setStarting(true)
    try {
      if (!camera?.granted) {
        const answer = await requestCamera()
        if (!answer.granted) {
          Alert.alert('Camera access needed', 'Allow camera access in Android settings to run the booth.')
          return
        }
      }
      void requestNotificationPermission()
      const saved = await (await eventStore()).save(s, Date.now())
      dispatch({ type: 'saved', event: saved })
      router.push({ pathname: '/event', params: { id: saved.id } })
    } catch (e) {
      Alert.alert('Could not start the event', String(e))
    } finally {
      setStarting(false)
    }
  }

  const scroll = useRef<React.ComponentRef<typeof ScrollView>>(null)
  const kb = useKeyboardScroll(scroll)

  return (
    <KeyboardAvoidingView behavior="height" className="flex-1 bg-mirror">
      <EnsureVisibleContext.Provider value={kb.ensureVisible}>
      <ScrollView
        ref={scroll}
        onScroll={kb.onScroll}
        scrollEventThrottle={32}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ paddingTop: insets.top + 20, paddingBottom: insets.bottom + 32 + kb.keyboard, paddingHorizontal: 20 }}
      >
        <Text className="text-ink text-3xl font-semibold mb-6">Photo Booth — Setup</Text>

        {outbox.items.length ? (
          <Section title="OUTBOX">
            <Button
              label={`Open outbox · ${outbox.summary.waiting} waiting${outbox.summary.needsAttention ? ` · ⚠ ${outbox.summary.needsAttention} need attention` : ''}`}
              onPress={() => router.push('/outbox')}
            />
          </Section>
        ) : null}

        <Section
          title="PREVIOUS EVENTS"
          right={<Button label="+ New" variant="quiet" onPress={() => dispatch({ type: 'new', lastUsed: events?.[0] ?? null })} />}
        >
          {events ? (
            <EventList
              events={events}
              selectedId={form.selectedId}
              onSelect={(e) => {
                dispatch({ type: 'select', event: e })
                setTemplateStatus({ kind: 'idle' })
              }}
              onDuplicate={setDuplicating}
              onDelete={remove}
              accounts={accounts}
            />
          ) : (
            <Text className="text-muted">Loading…</Text>
          )}
        </Section>

        <Section title="EVENT NAME">
          <Field
            value={s.name}
            onChangeText={(name) => dispatch({ type: 'patch', patch: { name } })}
            placeholder="e.g. Smith Wedding"
            autoCapitalize="words"
          />
          {form.selectedId && events?.find((e) => e.id === form.selectedId)?.name.toLowerCase() !== s.name.trim().toLowerCase() && s.name.trim() ? (
            <Text className="text-muted text-sm">A new name saves a new event; the original stays as it was.</Text>
          ) : null}
        </Section>

        <Section title="TEMPLATE">
          <TemplateCard template={s.template} status={templateStatus} onPhotos={() => choose(pickFromPhotos)} onFiles={() => choose(pickFromFiles)} />
        </Section>

        <Section title="CAMERA">
          <Segmented
            value={s.camera}
            onChange={(cam) => dispatch({ type: 'patch', patch: { camera: cam } })}
            options={[
              { value: 'front', label: 'Front' },
              { value: 'back', label: 'Back' },
            ]}
          />
          {camera && !camera.granted ? (
            <View className="mt-3">
              <Button label="Allow camera access" onPress={() => void requestCamera()} />
            </View>
          ) : null}
        </Section>

        <Section title="CAPTURE MODE">
          <Segmented
            value={s.mode}
            onChange={(mode) => dispatch({ type: 'patch', patch: { mode } })}
            options={[
              { value: 'countdown', label: 'Countdown' },
              { value: 'manual', label: 'Manual capture' },
              { value: 'select', label: 'Manual select' },
            ]}
          />
          <View className="mt-2">
            {s.mode === 'countdown' || s.mode === 'select' ? (
              <Stepper
                label={s.mode === 'select' ? 'Countdown (for retakes)' : 'Countdown'}
                value={s.countdownSeconds}
                min={SECONDS_MIN}
                max={SECONDS_MAX}
                suffix="s"
                onChange={(countdownSeconds) => dispatch({ type: 'patch', patch: { countdownSeconds } })}
              />
            ) : null}
            <Stepper
              label="Show photo for"
              value={s.showSeconds}
              min={SECONDS_MIN}
              max={SECONDS_MAX}
              suffix="s"
              onChange={(showSeconds) => dispatch({ type: 'patch', patch: { showSeconds } })}
            />
          </View>
        </Section>

        <Section title="SEND AS">
          <SendAs
            accounts={accounts}
            selectedId={s.accountId}
            onSelect={(accountId) => dispatch({ type: 'patch', patch: { accountId } })}
            onEdit={setEditing}
            onAdd={() => setEditing('new')}
          />
        </Section>

        <Section title="EMAIL">
          <Field label="Subject" value={s.subject} onChangeText={(subject) => dispatch({ type: 'patch', patch: { subject } })} />
          <Field
            label="Message"
            value={s.body}
            onChangeText={(body) => dispatch({ type: 'patch', patch: { body } })}
            multiline
            textAlignVertical="top"
            style={{ minHeight: 110 }}
          />
        </Section>

        {problem ? <Text className="text-warn text-base mb-3">{PROBLEMS[problem]}</Text> : null}
        <Button label={starting ? 'Starting…' : 'START EVENT'} variant="primary" disabled={!!problem || starting} onPress={start} />
      </ScrollView>
      </EnsureVisibleContext.Provider>

      {duplicating && events ? (
        <DuplicateSheet
          source={duplicating}
          takenNames={events.map((e) => e.name)}
          onCancel={() => setDuplicating(null)}
          onDuplicate={duplicate}
        />
      ) : null}

      {editing ? (
        <AccountSheet
          account={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={accountSaved}
          onDeleted={accountDeleted}
        />
      ) : null}
    </KeyboardAvoidingView>
  )
}
