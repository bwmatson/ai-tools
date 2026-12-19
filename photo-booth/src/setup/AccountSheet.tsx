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
  const preset = fields.provider === 'other' ? null : PRESETS[fields.provider]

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
      const saved = await store.save(account?.id ?? null, fields, typed ? password : null, Date.now())
      // A fixed login puts this account's stuck emails back in the queue, once the login is known to work.
      if (account && (typed || changesLogin(fieldsOf(account), fields))) {
        const pw = typed ? password : await store.password(saved.id)
        if (pw && (await verifyLogin(fields, pw))) void requeueAccount(saved.id)
      }
      onSaved(saved)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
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
            <View className="flex-row justify-between items-center mb-3">
              <Text className="text-ink text-xl font-semibold">{account ? 'Sending account' : 'Add sending account'}</Text>
              <Pressable accessibilityLabel="Close" onPress={onClose} className="w-11 h-11 items-center justify-center">
                <Text className="text-muted text-xl">✕</Text>
              </Pressable>
            </View>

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

            {password === null ? (
              <View className="mb-3">
                <Text className="text-muted text-sm mb-1">App password</Text>
                <View className="flex-row items-center justify-between min-h-12 rounded-xl bg-mirror border border-line px-3">
                  <Text className="text-ink text-base tracking-widest">{MASK}</Text>
                  <Button label="Change password" variant="quiet" onPress={() => setPassword('')} />
                </View>
              </View>
            ) : (
              <>
                <Field
                  label={account ? 'New app password' : 'App password'}
                  value={password}
                  onChangeText={(p) => {
                    setPassword(p)
                    setTest(null)
                  }}
                  secret
                  autoCapitalize="none"
                  autoCorrect={false}
                  placeholder={account ? 'Replaces the saved one' : ''}
                />
                {account ? <Button label="Keep the saved password" variant="quiet" onPress={() => setPassword(null)} /> : null}
              </>
            )}

            {preset ? (
              <>
                <Text className="text-muted text-sm mb-2">ⓘ {preset.help}</Text>
                <Text className="text-muted text-sm mb-3">
                  Server {fields.host}:{fields.port} {fields.security === 'ssl' ? 'SSL' : 'STARTTLS'}
                </Text>
              </>
            ) : (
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
            )}

            <Button
              label={busy === 'test' ? 'Sending…' : 'Send test email'}
              disabled={!!problem || busy !== null}
              onPress={runTest}
            />
            {test ? (
              <Text className={`mt-2 text-base ${test.ok ? 'text-green-400' : 'text-red-400'}`}>
                {test.ok ? '✔' : '✖'} {test.message}
              </Text>
            ) : null}

            {problem && (problem !== 'password' || password !== null) ? (
              <Text className="text-warn mt-3">{PROBLEMS[problem]}</Text>
            ) : null}
            {error ? <Text className="text-red-400 mt-3">{error}</Text> : null}

            <View className="flex-row mt-4">
              <Button
                label={busy === 'save' ? 'Saving…' : 'Save'}
                variant="primary"
                className="flex-1"
                disabled={!!problem || busy !== null}
                onPress={save}
              />
              {account ? <Button label="Delete" variant="danger" className="ml-3" disabled={busy !== null} onPress={remove} /> : null}
            </View>
          </ScrollView>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  )
}
