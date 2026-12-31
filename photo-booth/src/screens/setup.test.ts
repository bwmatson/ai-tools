// @vitest-environment jsdom
// The Setup screen and the sending-account sheet.
import { createElement, useEffect } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Setup from '../../app/index.tsx'
import { DEFAULT_SETTINGS } from '../events/config.ts'
import { AccountSheet } from '../setup/AccountSheet.tsx'
import { alerts, log, mount } from './rnTest.ts'

const h = vi.hoisted(() => ({
  events: [] as any[],
  accounts: [] as any[],
  unfinished: null as string | null,
  camera: { granted: false } as { granted: boolean } | null,
  answer: { granted: true },
  outbox: { items: [] as unknown[], summary: { waiting: 0, needsAttention: 0 } },
  fail: {} as Record<string, Error>,
  test: { ok: true, message: 'sent' },
  verified: true,
  password: 'saved-pw' as string | null,
}))

const call = async (name: string, args: unknown[], value: unknown) => {
  log.push([name, ...args.map((a) => (typeof a === 'number' && a > 1e9 ? 'now' : a))])
  if (h.fail[name]) throw h.fail[name]
  return value
}

vi.mock('react-native', async () => (await import('./rnTest.ts')).reactNative)
vi.mock('react-native-safe-area-context', () => ({ useSafeAreaInsets: () => ({ top: 4, bottom: 6 }) }))
vi.mock('expo-camera', () => ({
  useCameraPermissions: () => [h.camera, () => call('requestCamera', [], h.answer)],
}))
vi.mock('expo-router', () => ({
  router: { push: (to: unknown) => log.push(['push', to]) },
  useFocusEffect: (effect: () => void) => useEffect(effect, [effect]),
}))
vi.mock('../events/eventStore.ts', () => ({
  eventStore: async () => ({
    list: () => call('events.list', [], h.events),
    save: (s: object, at: number) => call('events.save', [s, at], { ...s, id: 'saved', createdAt: 1, lastUsedAt: 1 }),
    delete: async (id: string) => {
      await call('events.delete', [id], null)
      h.events = h.events.filter((e) => e.id !== id)
    },
    duplicate: (id: string, name: string, at: number) => call('events.duplicate', [id, name, at], { ...h.events[0], id: 'copy', name }),
  }),
}))
vi.mock('../mail/accountStore.ts', () => ({
  accountStore: async () => ({
    list: () => call('accounts.list', [], h.accounts),
    password: (id: string) => call('accounts.password', [id], h.password),
    save: (id: string | null, fields: object, pw: string | null, at: number) =>
      call('accounts.save', [id, fields, pw, at], { ...fields, id: id ?? 'new-id', createdAt: 1 }),
    delete: (id: string) => call('accounts.delete', [id], null),
  }),
}))
vi.mock('../mail/mailer.ts', () => ({
  sendTest: (fields: object, pw: string) => call('sendTest', [fields, pw], h.test),
  verifyLogin: (fields: object, pw: string) => call('verifyLogin', [fields, pw], h.verified),
}))
vi.mock('../outbox/runtime.ts', () => ({ requeueAccount: (id: string) => call('requeue', [id], null) }))
vi.mock('../mail/store.ts', () => ({ AccountInUseError: class AccountInUseError extends Error {} }))
vi.mock('../outbox/notify.ts', () => ({ requestNotificationPermission: () => call('notifications', [], null) }))
vi.mock('../session/sessionStore.ts', () => ({ sessionStore: async () => ({ latestEventId: async () => h.unfinished }) }))
vi.mock('../outbox/useOutbox.ts', () => ({ useOutbox: () => h.outbox }))
vi.mock('../template/load.ts', async () => {
  class TemplateError extends Error {}
  return {
    TemplateError,
    loadTemplate: (picked: unknown) => call('loadTemplate', [picked], { file: 'f', frames: [{}] }),
    pickFromFiles: () => call('pickFiles', [], null),
    pickFromPhotos: () => call('pickPhotos', [], { uri: 'x' }),
  }
})
vi.mock('../ui/controls.tsx', async () => {
  const { stub } = await import('./rnTest.ts')
  return { Button: stub('Button'), Field: stub('Field'), Section: stub('Section'), Segmented: stub('Segmented'), Stepper: stub('Stepper') }
})
vi.mock('../ui/keyboardScroll.tsx', async () => {
  const { createContext } = await import('react')
  return {
    EnsureVisibleContext: createContext(null),
    useKeyboardScroll: () => ({ ensureVisible: () => {}, onScroll: () => {}, keyboard: 100 }),
  }
})
vi.mock('../setup/DuplicateSheet.tsx', async () => ({ DuplicateSheet: (await import('./rnTest.ts')).stub('DuplicateSheet') }))
vi.mock('../setup/EventList.tsx', async () => ({ EventList: (await import('./rnTest.ts')).stub('EventList') }))
vi.mock('../setup/SendAs.tsx', async () => ({ SendAs: (await import('./rnTest.ts')).stub('SendAs') }))
vi.mock('../setup/TemplateCard.tsx', async () => ({ TemplateCard: (await import('./rnTest.ts')).stub('TemplateCard') }))

const account = (more: object = {}) => ({
  id: 'acc',
  createdAt: 1,
  name: 'Booth',
  address: 'booth@gmail.com',
  provider: 'gmail',
  username: '',
  host: 'smtp.gmail.com',
  port: 465,
  security: 'ssl',
  ...more,
})
const event = (id: string, more: object = {}) => ({
  ...DEFAULT_SETTINGS,
  id,
  name: `E ${id}`,
  accountId: 'acc',
  template: { file: 'f', name: 't', width: 1, height: 1, detectMode: 'alpha', frames: [{ x: 0, y: 0, w: 1, h: 1 }] },
  createdAt: 1,
  lastUsedAt: 1,
  ...more,
})

let page: Awaited<ReturnType<typeof mount>>
const only = (kind: string, i = 0) => page.all(kind)[i]!
const calls = () => log.splice(0) as unknown[][]
const names = () => calls().map((c) => c[0])
const text = () => page.text()
const startDisabled = () => page.find('START EVENT').disabled
const values = (kind: string) => page.all(kind).map((p) => p.value)
const field = (label: string | undefined) => page.all('Field').find((f) => f.label === label)
const sheetOpen = () => page.all('modal').length === 1
/** Presses the alert's second button, the one that goes ahead. */
const confirm = () => page.run(() => alerts.at(-1)!.buttons![1]!.onPress())

beforeEach(() => {
  log.length = 0
  alerts.length = 0
  Object.assign(h, {
    events: [],
    accounts: [],
    unfinished: null,
    camera: { granted: false },
    answer: { granted: true },
    outbox: { items: [], summary: { waiting: 0, needsAttention: 0 } },
    fail: {},
    test: { ok: true, message: 'sent' },
    verified: true,
    password: 'saved-pw',
  })
})
afterEach(async () => {
  await page.unmount()
  document.body.innerHTML = ''
})

describe('Setup', () => {
  it('starts empty, fills the form and reports what is missing', async () => {
    page = await mount(createElement(Setup))
    expect(calls()).toEqual([['events.list'], ['accounts.list']])
    expect(only('EventList')).toMatchObject({ events: [], selectedId: null })
    expect(values('Field')).toEqual(['', DEFAULT_SETTINGS.subject, DEFAULT_SETTINGS.body])
    expect(values('Segmented')).toEqual(['front', 'countdown'])
    expect(page.all('Stepper').map((p) => [p.label, p.value])).toEqual([['Countdown', 5], ['Show photo for', 5]])
    expect([text().includes('Give the event a name.'), startDisabled()]).toEqual([true, true])

    await page.run(() => only('Field', 0).onChangeText('Party'))
    expect(text()).toContain('Choose a template.')
    await page.run(() => only('TemplateCard').onPhotos())
    expect(calls()).toEqual([['pickPhotos'], ['loadTemplate', { uri: 'x' }]])
    expect(only('TemplateCard')).toMatchObject({ template: { file: 'f' }, status: { kind: 'idle' } })
    expect(text()).toContain('Choose the account to send from.')
    await page.run(() => only('TemplateCard').onFiles())
    expect(calls()).toEqual([['pickFiles']])

    h.accounts = [account()]
    await page.run(() => only('SendAs').onAdd())
    expect(sheetOpen()).toBe(true)
    expect(text()).toContain('Add sending account')
    await page.run(() => only('modal').onRequestClose())
    expect(sheetOpen()).toBe(false)

    await page.run(() => only('SendAs').onSelect('acc'))
    expect(only('SendAs').selectedId).toBe('acc')
    await page.run(() => only('Segmented', 0).onChange('back'))
    await page.run(() => only('Segmented', 1).onChange('manual'))
    expect(page.all('Stepper').map((p) => p.label)).toEqual(['Show photo for'])
    await page.run(() => only('Segmented', 1).onChange('select'))
    await page.run(() => only('Stepper', 0).onChange(9))
    await page.run(() => only('Stepper', 1).onChange(8))
    await page.run(() => only('Field', 1).onChangeText('subj'))
    await page.run(() => only('Field', 2).onChangeText('body'))
    expect(values('Segmented')).toEqual(['back', 'select'])
    expect(page.all('Stepper').map((p) => [p.label, p.value])).toEqual([['Countdown (for retakes)', 9], ['Show photo for', 8]])
    expect(values('Field')).toEqual(['Party', 'subj', 'body'])

    calls()
    await page.press('Allow camera access')
    expect(calls()).toEqual([['requestCamera']])
  })

  it('opens on the last event, goes back to an unfinished session, and starts', async () => {
    h.events = [event('one'), event('two', { mode: 'manual' })]
    h.accounts = [account()]
    h.unfinished = 'two'
    h.outbox = { items: [1], summary: { waiting: 2, needsAttention: 1 } }
    page = await mount(createElement(Setup))
    expect(calls()).toEqual([['events.list'], ['accounts.list'], ['push', { pathname: '/event', params: { id: 'two' } }]])
    expect(only('EventList').selectedId).toBe('one')
    expect([field(undefined)!.value, startDisabled()]).toEqual(['E one', false])
    await page.press('Open outbox · 2 waiting · ⚠ 1 need attention')
    expect(calls()).toEqual([['push', '/outbox']])

    const NEW_NAME = 'A new name saves a new event'
    await page.run(() => only('Field', 0).onChangeText('e ONE '))
    expect(text()).not.toContain(NEW_NAME)
    await page.run(() => only('Field', 0).onChangeText('Other'))
    expect(text()).toContain(NEW_NAME)

    await page.press('START EVENT')
    const started = calls()
    expect(started.map((c) => c[0])).toEqual(['requestCamera', 'notifications', 'events.save', 'push'])
    expect(started[2]).toEqual(['events.save', expect.objectContaining({ name: 'Other', accountId: 'acc' }), 'now'])
    expect(started[3]).toEqual(['push', { pathname: '/event', params: { id: 'saved' } }])
    expect(only('EventList').selectedId).toBe('saved')

    h.answer = { granted: false }
    await page.press('START EVENT')
    expect(names()).toEqual(['requestCamera', 'alert'])
    expect(alerts.at(-1)!.title).toBe('Camera access needed')

    h.answer = { granted: true }
    h.fail['events.save'] = new Error('full')
    await page.press('START EVENT')
    expect(names()).toEqual(['requestCamera', 'notifications', 'events.save', 'alert'])
    expect(alerts.at(-1)).toMatchObject({ title: 'Could not start the event', message: 'Error: full' })
    expect(startDisabled()).toBe(false)
  })

  it('selects, deletes and duplicates events', async () => {
    h.events = [event('one'), event('two')]
    h.accounts = [account()]
    h.outbox = { items: [1], summary: { waiting: 0, needsAttention: 0 } }
    page = await mount(createElement(Setup))
    expect(text()).toContain('Setup')
    expect(page.find('Open outbox · 0 waiting')).toBeDefined()
    await page.run(() => only('EventList').onSelect(h.events[1]))
    expect([only('EventList').selectedId, only('Field', 0).value]).toEqual(['two', 'E two'])

    await page.run(() => only('EventList').onDuplicate(h.events[0]))
    expect(only('DuplicateSheet')).toMatchObject({ source: { id: 'one' }, takenNames: ['E one', 'E two'] })
    calls()
    await page.run(() => only('DuplicateSheet').onDuplicate('Copy'))
    expect(calls().slice(0, 1)).toEqual([['events.duplicate', 'one', 'Copy', expect.anything()]])
    expect(page.all('DuplicateSheet')).toHaveLength(0)
    expect([only('EventList').selectedId, only('Field', 0).value]).toEqual(['copy', 'Copy'])
    await page.run(() => only('EventList').onDuplicate(h.events[0]))
    await page.run(() => only('DuplicateSheet').onCancel())
    expect(page.all('DuplicateSheet')).toHaveLength(0)

    calls()
    await page.run(() => only('EventList').onDelete(h.events[0]))
    expect(calls()).toEqual([['alert', 'Delete “E one”?', 'Its settings and its copy of the template are deleted.', ['Cancel', 'Delete']]])
    await confirm()
    expect(calls().slice(0, 1)).toEqual([['events.delete', 'one']])
    // Deleting another leaves the form alone.
    expect(only('Field', 0).value).toBe('Copy')

    await page.run(() => only('EventList').onSelect(h.events[0]))
    await page.run(() => only('EventList').onDelete(h.events[0]))
    await confirm()
    expect([only('EventList').selectedId, only('Field', 0).value]).toEqual([null, ''])
    await page.run(() => only('Field', 0).onChangeText('typed'))
    await page.press('+ New')
    expect([only('EventList').selectedId, only('Field', 0).value]).toEqual([null, ''])
  })

  it('keeps the chosen account straight through edits and deletes', async () => {
    h.events = [event('one')]
    h.accounts = [account(), account({ id: 'b', name: 'B' })]
    page = await mount(createElement(Setup))
    const chosen = () => only('SendAs').selectedId
    await page.run(() => only('SendAs').onEdit(h.accounts[1]))
    expect([sheetOpen(), field('Name')!.value]).toEqual([true, 'B'])
    calls()
    await page.press('Save')
    expect(names()).toEqual(['accounts.save', 'accounts.list'])
    expect([sheetOpen(), chosen()]).toEqual([false, 'acc'])

    await page.run(() => only('SendAs').onAdd())
    await page.run(() => field('Name')!.onChangeText('New'))
    await page.run(() => field('Email address')!.onChangeText('n@x.com'))
    await page.run(() => field('App password')!.onChangeText('pw'))
    await page.press('Save')
    expect(chosen()).toBe('new-id')

    await page.run(() => only('SendAs').onEdit(h.accounts[1]))
    calls()
    await page.press('Delete')
    await confirm()
    expect(names()).toEqual(['alert', 'accounts.delete', 'accounts.list'])
    expect([sheetOpen(), chosen()]).toEqual([false, 'new-id'])

    await page.run(() => only('SendAs').onSelect('acc'))
    await page.run(() => only('SendAs').onEdit(h.accounts[0]))
    await page.press('Delete')
    await confirm()
    expect(chosen()).toBeNull()
    expect(text()).toContain('Choose the account to send from.')
  })

  it('says when loading or a template fails', async () => {
    h.fail = { 'events.list': new Error('db'), loadTemplate: new Error('bad') }
    h.camera = null
    page = await mount(createElement(Setup))
    expect(alerts.at(-1)).toMatchObject({ title: 'Could not load saved events', message: 'Error: db' })
    expect(text()).toContain('Loading…')
    expect(() => page.find('Allow camera access')).toThrow()
    await page.run(() => only('TemplateCard').onPhotos())
    expect(only('TemplateCard').status).toEqual({ kind: 'error', message: 'That template could not be opened (Error: bad).' })
    const { TemplateError } = await import('../template/load.ts')
    h.fail.loadTemplate = new TemplateError('Too small.')
    await page.run(() => only('TemplateCard').onPhotos())
    expect(only('TemplateCard').status).toEqual({ kind: 'error', message: 'Too small.' })
  })
})

describe('AccountSheet', () => {
  const sheet = async (edit: ReturnType<typeof account> | null) =>
    mount(
      createElement(AccountSheet, {
        account: edit as never,
        onClose: () => log.push(['close']),
        onSaved: (a) => log.push(['saved', a.id]),
        onDeleted: (id) => log.push(['deleted', id]),
      }),
    )
  const type = (label: string, value: string) => page.run(() => field(label)!.onChangeText(value))
  const disabled = () => [page.find('Send test email').disabled, page.find('Save').disabled]
  const labels = () => page.all('Field').map((f) => f.label)

  it('adds a Gmail account', async () => {
    page = await sheet(null)
    expect(text()).toContain('Add sending account')
    expect(labels()).toEqual(['Name', 'Email address', 'App password'])
    expect(text()).toContain('Server smtp.gmail.com:465 SSL')
    expect(text()).toContain('Give the account a name.')
    expect(() => page.find('Delete')).toThrow()
    await type('Name', 'Booth')
    await type('Email address', 'booth@gmail.com')
    expect(text()).toContain('Enter the app password.')
    expect(disabled()).toEqual([true, true])
    await type('App password', 'pw')
    expect(disabled()).toEqual([false, false])

    await page.press('Send test email')
    expect(calls()).toEqual([['sendTest', expect.objectContaining({ name: 'Booth', address: 'booth@gmail.com' }), 'pw']])
    expect(text()).toContain('✔ sent')
    h.test = { ok: false, message: 'no' }
    await page.press('Send test email')
    expect(text()).toContain('✖ no')
    await type('Name', 'Booth 2')
    expect(text()).not.toContain('✖ no')
    calls()
    await page.press('Save')
    expect(calls()).toEqual([
      ['accounts.save', null, expect.objectContaining({ name: 'Booth 2', provider: 'gmail' }), 'pw', 'now'],
      ['saved', 'new-id'],
    ])
  })

  it('sets up another server', async () => {
    page = await sheet(null)
    await page.run(() => only('Segmented', 0).onChange('other'))
    expect(labels()).toEqual(['Name', 'Email address', 'App password', 'SMTP server', 'Port', 'Username (if not the address)'])
    await type('Name', 'S')
    await type('Email address', 'a@b.co')
    await type('App password', 'pw')
    await type('SMTP server', '')
    expect(text()).toContain('Enter the SMTP server.')
    await type('SMTP server', 'mail.b.co')
    await type('Port', 'x')
    expect(text()).toContain('Enter a port from 1 to 65535.')
    expect([field('Port')!.value, ...disabled()]).toEqual(['', true, true])
    await type('Port', '2 5')
    await page.run(() => only('Segmented', 1).onChange('starttls'))
    await type('Username (if not the address)', 'me')
    expect([field('Port')!.value, only('Segmented', 1).value, ...disabled()]).toEqual(['25', 'starttls', false, false])
    await page.run(() => only('Segmented', 0).onChange('outlook'))
    expect(labels()).toEqual(['Name', 'Email address', 'App password'])
    expect(text()).toMatch(/Server \S+:587 STARTTLS/)
    await page.press('Close')
    expect(calls()).toEqual([['close']])
  })

  it('edits a saved account without showing its password', async () => {
    page = await sheet(account())
    expect(text()).toContain('Sending account')
    expect(text()).toContain('••••••••')
    expect(labels()).toEqual(['Name', 'Email address'])
    await page.press('Send test email')
    expect(calls()).toEqual([['accounts.password', 'acc'], ['sendTest', expect.anything(), 'saved-pw']])
    h.password = null
    await page.press('Send test email')
    expect(calls()).toEqual([['accounts.password', 'acc']])
    expect(text()).toContain('✖ No saved password: enter it again.')
    await page.press('Save')
    // Nothing about the login changed, so nothing is verified or requeued.
    expect(calls()).toEqual([['accounts.save', 'acc', expect.not.objectContaining({ id: 'acc' }), null, 'now'], ['saved', 'acc']])
  })

  it('requeues stuck email after the login is fixed', async () => {
    page = await sheet(account())
    await page.press('Change password')
    expect(labels()).toContain('New app password')
    await page.press('Keep the saved password')
    expect(labels()).not.toContain('New app password')
    await page.press('Change password')
    await type('New app password', 'new')
    await page.press('Save')
    let done = calls()
    expect(done.map((c) => c[0])).toEqual(['accounts.save', 'verifyLogin', 'requeue', 'saved'])
    expect([done[0]![3], done[1]![2], done[2]![1]]).toEqual(['new', 'new', 'acc'])

    await page.unmount()
    page = await sheet(account({ provider: 'other' }))
    h.password = 'saved-pw'
    h.verified = false
    await type('SMTP server', 'other.host')
    await page.press('Save')
    done = calls()
    expect(done.map((c) => c[0])).toEqual(['accounts.save', 'accounts.password', 'verifyLogin', 'saved'])
    expect(done[2]![2]).toBe('saved-pw')

    await page.unmount()
    page = await sheet(account({ provider: 'other' }))
    h.verified = true
    h.password = null
    await type('SMTP server', 'third.host')
    await page.press('Save')
    expect(names()).toEqual(['accounts.save', 'accounts.password', 'saved'])
  })

  it('shows errors and deletes', async () => {
    h.fail = { 'accounts.save': new Error('disk'), 'accounts.delete': new Error('nope') }
    page = await sheet(account())
    const remove = async () => {
      await page.press('Delete')
      await confirm()
    }
    await page.press('Save')
    expect(text()).toContain('disk')
    expect(disabled()).toEqual([false, false])
    calls()
    await remove()
    expect(calls()[0]).toEqual([
      'alert',
      'Delete “Booth”?',
      'Its saved password is deleted too. Events that used it need another account.',
      ['Cancel', 'Delete'],
    ])
    expect(text()).toContain('Error: nope')
    const { AccountInUseError } = await import('../mail/store.ts')
    h.fail['accounts.delete'] = new (AccountInUseError as new (m: string) => Error)('2 emails')
    await remove()
    expect(text()).toContain('2 emails. Send or delete them first.')
    expect(page.find('Delete').disabled).toBe(false)
    h.fail = {}
    calls()
    await remove()
    expect(calls().slice(1)).toEqual([['accounts.delete', 'acc'], ['deleted', 'acc']])
  })
})
