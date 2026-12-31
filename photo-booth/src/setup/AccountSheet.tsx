import { useState } from 'react'
import { Alert, KeyboardAvoidingView, Modal, Pressable, ScrollView, Text, View } from 'react-native'
import {
  EMPTY_ACCOUNT,
  PRESETS,
  accountProblem,
  changesLogin,
  withProvider,
  type Account,
  type AccountFields,
  type AccountProblem,
  type Provider,
} from '../mail/account.ts'
import { accountStore } from '../mail/accountStore.ts'
import { sendTest, verifyLogin, type TestResult } from '../mail/mailer.ts'
import { requeueAccount } from '../outbox/runtime.ts'
import { AccountInUseError } from '../mail/store.ts'
import { Button, Field, Segmented } from '../ui/controls.tsx'
import { messageOf } from '../ui/messageOf.ts'

const MASK = '••••••••'

const PROBLEMS: Record<AccountProblem, string> = {
  name: 'Give the account a name.',
  address: 'Enter the email address to send from.',
  host: 'Enter the SMTP server.',
  port: 'Enter a port from 1 to 65535.',
  password: 'Enter the app password.',
}

function fieldsOf(a: Account): AccountFields {
  const { id: _id, createdAt: _c, ...fields } = a
  return fields
}

type Patch = (p: Partial<AccountFields>) => void

function SheetHeader({ title, onClose }: { title: string; onClose: () => void }) {
  return (
    <View className="flex-row justify-between items-center mb-3">
      <Text className="text-ink text-xl font-semibold">{title}</Text>
      <Pressable accessibilityLabel="Close" onPress={onClose} className="w-11 h-11 items-center justify-center">
        <Text className="text-muted text-xl">✕</Text>
      </Pressable>
    </View>
  )
}

/** The saved password as dots, or a field for a new one (`password` null keeps the saved one). */
function PasswordField({
  password,
  saved,
  onChange,
  onType,
}: {
  password: string | null
  /** The account already has one. */
  saved: boolean
  onChange: (password: string | null) => void
  onType: (password: string) => void
}) {
  if (password === null)
    return (
      <View className="mb-3">
        <Text className="text-muted text-sm mb-1">App password</Text>
        <View className="flex-row items-center justify-between min-h-12 rounded-xl bg-mirror border border-line px-3">
          <Text className="text-ink text-base tracking-widest">{MASK}</Text>
          <Button label="Change password" variant="quiet" onPress={() => onChange('')} />
        </View>
      </View>
    )
  return (
    <>
      <Field
        label={saved ? 'New app password' : 'App password'}
        value={password}
        onChangeText={onType}
        secret
        autoCapitalize="none"
        autoCorrect={false}
        placeholder={saved ? 'Replaces the saved one' : ''}
      />
      {saved ? <Button label="Keep the saved password" variant="quiet" onPress={() => onChange(null)} /> : null}
    </>
  )
}

/** A provider's server and its help, or the fields for any other server. */
function ServerFields({ fields, patch }: { fields: AccountFields; patch: Patch }) {
  const preset = fields.provider === 'other' ? null : PRESETS[fields.provider]
  if (preset)
    return (
      <>
        <Text className="text-muted text-sm mb-2">ⓘ {preset.help}</Text>
        <Text className="text-muted text-sm mb-3">
          Server {fields.host}:{fields.port} {fields.security === 'ssl' ? 'SSL' : 'STARTTLS'}
        </Text>
      </>
    )
  return (
    <>
      <Field label="SMTP server" value={fields.host} onChangeText={(host) => patch({ host })} autoCapitalize="none" autoCorrect={false} />
      <Field
        label="Port"
        value={fields.port ? String(fields.port) : ''}
        onChangeText={(t) => patch({ port: Number(t.replace(/\D/g, '')) || 0 })}
        keyboardType="number-pad"
      />
      <View className="mb-3">
        <Segmented
          value={fields.security}
          onChange={(security) => patch({ security })}
          options={[
            { value: 'ssl', label: 'SSL (465)' },
            { value: 'starttls', label: 'STARTTLS (587)' },
          ]}
        />
      </View>
      <Field
        label="Username (if not the address)"
        value={fields.username}
        onChangeText={(username) => patch({ username })}
        autoCapitalize="none"
        autoCorrect={false}
      />
    </>
  )
}

/** The test's outcome, what is still missing and what went wrong. */
function Outcome({ test, problem, typing, error }: { test: TestResult | null; problem: AccountProblem | null; typing: boolean; error: string }) {
  return (
    <>
      {test ? (
        <Text className={`mt-2 text-base ${test.ok ? 'text-green-400' : 'text-red-400'}`}>
          {test.ok ? '✔' : '✖'} {test.message}
        </Text>
      ) : null}

      {problem && (problem !== 'password' || typing) ? (
        <Text className="text-warn mt-3">{PROBLEMS[problem]}</Text>
      ) : null}
      {error ? <Text className="text-red-400 mt-3">{error}</Text> : null}
    </>
  )
}

function SaveRow({
  saving,
  blocked,
  busy,
  onSave,
  onDelete,
}: {
  saving: boolean
  /** Something is still missing from the account. */
  blocked: boolean
  busy: boolean
  onSave: () => void
  /** Only for a saved account. */
  onDelete?: () => void
}) {
  return (
    <View className="flex-row mt-4">
      <Button
        label={saving ? 'Saving…' : 'Save'}
        variant="primary"
        className="flex-1"
        disabled={blocked || busy}
        onPress={onSave}
      />
      {onDelete ? <Button label="Delete" variant="danger" className="ml-3" disabled={busy} onPress={onDelete} /> : null}
    </View>
  )
}

/** A fixed login puts this account's stuck emails back in the queue, once the login is known to work. */
async function requeueIfFixed(before: Account, fields: AccountFields, newPassword: string | null, savedId: string) {
  if (newPassword === null && !changesLogin(fieldsOf(before), fields)) return
  const pw = newPassword ?? (await (await accountStore()).password(savedId))
  if (pw && (await verifyLogin(fields, pw))) void requeueAccount(savedId)
}

/**
 * Adds or edits a sending account. A saved password is never shown or read
 * back into the form: it shows as dots, and "Change password" replaces it.
 */
export function AccountSheet({
  account,
  onClose,
  onSaved,
  onDeleted,
}: {
  /** The account to edit; null to add one. */
  account: Account | null
  onClose: () => void
  onSaved: (a: Account) => void
  onDeleted: (id: string) => void
}) {
  const [fields, setFields] = useState<AccountFields>(() => (account ? fieldsOf(account) : { ...EMPTY_ACCOUNT }))
  // The new password, if one is being typed; null keeps the saved one.
  const [password, setPassword] = useState<string | null>(account ? null : '')
  const [busy, setBusy] = useState<'save' | 'test' | 'delete' | null>(null)
  const [test, setTest] = useState<TestResult | null>(null)
  const [error, setError] = useState('')

  const patch = (p: Partial<AccountFields>) => {
    setFields((f) => ({ ...f, ...p }))
    setTest(null)
  }
  const typed = password !== null && password.length > 0
  const problem = accountProblem(fields, typed || !!account)
  const newPassword = typed ? password : null

  const runTest = async () => {
    setBusy('test')
    setTest(null)
    try {
      const pw = typed ? password : await (await accountStore()).password(account!.id)
      setTest(pw ? await sendTest(fields, pw) : { ok: false, message: 'No saved password: enter it again.' })
    } finally {
      setBusy(null)
    }
  }

  const save = async () => {
    setBusy('save')
    setError('')
    try {
      // App passwords are often shown with spaces (Gmail: "abcd efgh ijkl mnop"); the server takes them either way.
      const store = await accountStore()
      const saved = await store.save(account?.id ?? null, fields, newPassword, Date.now())
      if (account) await requeueIfFixed(account, fields, newPassword, saved.id)
      onSaved(saved)
    } catch (e) {
      setError(messageOf(e))
      setBusy(null)
    }
  }

  const remove = () =>
    Alert.alert(`Delete “${account!.name}”?`, 'Its saved password is deleted too. Events that used it need another account.', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Delete',
        style: 'destructive',
        onPress: async () => {
          setBusy('delete')
          try {
            await (await accountStore()).delete(account!.id)
            onDeleted(account!.id)
          } catch (e) {
            setError(e instanceof AccountInUseError ? `${e.message}. Send or delete them first.` : String(e))
            setBusy(null)
          }
        },
      },
    ])

  return (
    <Modal transparent animationType="fade" visible onRequestClose={onClose}>
      <KeyboardAvoidingView behavior="padding" className="flex-1 bg-black/70 justify-center px-4">
        <View className="rounded-2xl bg-panel border border-line max-h-full">
          <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 20 }}>
            <SheetHeader title={account ? 'Sending account' : 'Add sending account'} onClose={onClose} />

            <View className="mb-3">
              <Segmented<Provider>
                value={fields.provider}
                onChange={(p) => {
                  setFields((f) => withProvider(f, p))
                  setTest(null)
                }}
                options={[
                  { value: 'gmail', label: 'Gmail' },
                  { value: 'outlook', label: 'Outlook' },
                  { value: 'other', label: 'Other' },
                ]}
              />
            </View>

            <Field label="Name" value={fields.name} onChangeText={(name) => patch({ name })} placeholder="e.g. Booth Gmail" />
            <Field
              label="Email address"
              value={fields.address}
              onChangeText={(address) => patch({ address })}
              placeholder="booth@gmail.com"
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="email-address"
            />

            <PasswordField
              password={password}
              saved={!!account}
              onChange={setPassword}
              onType={(p) => {
                setPassword(p)
                setTest(null)
              }}
            />

            <ServerFields fields={fields} patch={patch} />

            <Button
              label={busy === 'test' ? 'Sending…' : 'Send test email'}
              disabled={!!problem || busy !== null}
              onPress={runTest}
            />
            <Outcome test={test} problem={problem} typing={password !== null} error={error} />

            <SaveRow
              saving={busy === 'save'}
              blocked={!!problem}
              busy={busy !== null}
              onSave={save}
              onDelete={account ? remove : undefined}
            />
          </ScrollView>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  )
}
