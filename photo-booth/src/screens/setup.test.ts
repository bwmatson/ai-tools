// @vitest-environment jsdom
// Characterization of the Setup screen and the sending-account sheet.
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
const step = (title: string) => {
  page.shot(title)
  expect(log.splice(0)).toMatchSnapshot(title)
}
const done = () => expect(page.steps.join('\n')).toMatchSnapshot('markup')
const only = (kind: string, i = 0) => page.all(kind)[i]!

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
    step('empty')
    await page.run(() => only('Field', 0).onChangeText('Party'))
    step('named')
    await page.run(() => only('TemplateCard').onPhotos())
    step('template')
    await page.run(() => only('TemplateCard').onFiles())
    step('nothing picked')
    h.accounts = [account()]
    await page.run(() => only('SendAs').onAdd())
    step('adding an account')
    await page.run(() => only('modal').onRequestClose())
    step('closed')
    await page.run(() => only('SendAs').onSelect('acc'))
    await page.run(() => only('Segmented', 0).onChange('back'))
    await page.run(() => only('Segmented', 1).onChange('manual'))
    step('manual')
    await page.run(() => only('Segmented', 1).onChange('select'))
    await page.run(() => only('Stepper', 0).onChange(9))
    await page.run(() => only('Stepper', 1).onChange(8))
    await page.run(() => only('Field', 1).onChangeText('subj'))
    await page.run(() => only('Field', 2).onChangeText('body'))
    step('select')
    await page.press('Allow camera access')
    step('asked for the camera')
    done()
  })

  it('opens on the last event, goes back to an unfinished session, and starts', async () => {
    h.events = [event('one'), event('two', { mode: 'manual' })]
    h.accounts = [account()]
    h.unfinished = 'two'
    h.outbox = { items: [1], summary: { waiting: 2, needsAttention: 1 } }
    page = await mount(createElement(Setup))
    step('opened')
    await page.press('Open outbox · 2 waiting · ⚠ 1 need attention')
    await page.run(() => only('Field', 0).onChangeText('e ONE '))
    step('same name, other case')
    await page.run(() => only('Field', 0).onChangeText('Other'))
    step('new name')
    await page.press('START EVENT')
    step('started')
    h.answer = { granted: false }
    await page.press('START EVENT')
    step('refused the camera')
    h.answer = { granted: true }
    h.camera = { granted: true }
    h.fail['events.save'] = new Error('full')
    await page.press('START EVENT')
    step('save failed')
    done()
  })

  it('selects, deletes and duplicates events', async () => {
    h.events = [event('one'), event('two')]
    h.accounts = [account()]
    h.outbox = { items: [1], summary: { waiting: 0, needsAttention: 0 } }
    page = await mount(createElement(Setup))
    step('opened')
    await page.run(() => only('EventList').onSelect(h.events[1]))
    step('selected two')
    await page.run(() => only('EventList').onDuplicate(h.events[0]))
    step('duplicating')
    await page.run(() => only('DuplicateSheet').onDuplicate('Copy'))
    step('duplicated')
    await page.run(() => only('EventList').onDuplicate(h.events[0]))
    await page.run(() => only('DuplicateSheet').onCancel())
    step('cancelled')
    await page.run(() => only('EventList').onDelete(h.events[0]))
    await page.run(() => alerts.at(-1)!.buttons![1]!.onPress())
    step('deleted another')
    await page.run(() => only('EventList').onSelect(h.events[0]))
    await page.run(() => only('EventList').onDelete(h.events[0]))
    await page.run(() => alerts.at(-1)!.buttons![1]!.onPress())
    step('deleted the chosen one')
    await page.press('+ New')
    step('new')
    done()
  })

  it('keeps the chosen account straight through edits and deletes', async () => {
    h.events = [event('one')]
    h.accounts = [account(), account({ id: 'b', name: 'B' })]
    page = await mount(createElement(Setup))
    step('opened')
    await page.run(() => only('SendAs').onEdit(h.accounts[1]))
    step('editing b')
    await page.press('Save')
    step('saved b, still acc')
    await page.run(() => only('SendAs').onAdd())
    await page.run(() => only('Field', 3).onChangeText('New'))
    await page.run(() => only('Field', 4).onChangeText('n@x.com'))
    await page.run(() => only('Field', 5).onChangeText('pw'))
    await page.press('Save')
    step('added one, now chosen')
    await page.run(() => only('SendAs').onEdit(h.accounts[1]))
    await page.press('Delete')
    await page.run(() => alerts.at(-1)!.buttons![1]!.onPress())
    step('deleted b')
    await page.run(() => only('SendAs').onSelect('acc'))
    await page.run(() => only('SendAs').onEdit(h.accounts[0]))
    await page.press('Delete')
    await page.run(() => alerts.at(-1)!.buttons![1]!.onPress())
    step('deleted the chosen one')
    done()
  })

  it('says when loading or a template fails', async () => {
    h.fail = { 'events.list': new Error('db'), loadTemplate: new Error('bad') }
    h.camera = null
    page = await mount(createElement(Setup))
    step('load failed')
    await page.run(() => only('TemplateCard').onPhotos())
    step('template failed')
    const { TemplateError } = await import('../template/load.ts')
    h.fail.loadTemplate = new TemplateError('Too small.')
    await page.run(() => only('TemplateCard').onPhotos())
    step('template refused')
    done()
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

  it('adds a Gmail account', async () => {
    page = await sheet(null)
    step('blank')
    await page.run(() => only('Field', 0).onChangeText('Booth'))
    await page.run(() => only('Field', 1).onChangeText('booth@gmail.com'))
    step('needs a password')
    await page.run(() => only('Field', 2).onChangeText('pw'))
    step('ready')
    await page.press('Send test email')
    step('tested')
    h.test = { ok: false, message: 'no' }
    await page.press('Send test email')
    step('test failed')
    await page.run(() => only('Field', 0).onChangeText('Booth 2'))
    step('edit clears the test')
    await page.press('Save')
    step('saved')
    done()
  })

  it('sets up another server', async () => {
    page = await sheet(null)
    await page.run(() => only('Segmented', 0).onChange('other'))
    step('other')
    await page.run(() => only('Field', 0).onChangeText('S'))
    await page.run(() => only('Field', 1).onChangeText('a@b.co'))
    await page.run(() => only('Field', 2).onChangeText('pw'))
    await page.run(() => only('Field', 3).onChangeText(''))
    step('no host')
    await page.run(() => only('Field', 3).onChangeText('mail.b.co'))
    await page.run(() => only('Field', 4).onChangeText('x'))
    step('no port')
    await page.run(() => only('Field', 4).onChangeText('2 5'))
    await page.run(() => only('Segmented', 1).onChange('starttls'))
    await page.run(() => only('Field', 5).onChangeText('me'))
    step('filled')
    await page.run(() => only('Segmented', 0).onChange('outlook'))
    step('outlook')
    await page.press('Close')
    step('close')
    done()
  })

  it('edits a saved account without showing its password', async () => {
    page = await sheet(account())
    step('masked')
    await page.press('Send test email')
    step('tested with the saved password')
    h.password = null
    await page.press('Send test email')
    step('no saved password')
    await page.press('Save')
    step('saved unchanged')
    done()
  })

  it('requeues stuck email after the login is fixed', async () => {
    page = await sheet(account())
    await page.press('Change password')
    step('new password field')
    await page.press('Keep the saved password')
    step('kept')
    await page.press('Change password')
    await page.run(() => only('Field', 2).onChangeText('new'))
    await page.press('Save')
    step('new password verified')
    await page.unmount()
    page = await sheet(account({ provider: 'other' }))
    h.password = 'saved-pw'
    h.verified = false
    await page.run(() => only('Field', 2).onChangeText('other.host'))
    await page.press('Save')
    step('login changed, not verified')
    await page.unmount()
    page = await sheet(account({ provider: 'other' }))
    h.verified = true
    h.password = null
    await page.run(() => only('Field', 2).onChangeText('third.host'))
    await page.press('Save')
    step('no password to verify')
    done()
  })

  it('shows errors and deletes', async () => {
    h.fail = { 'accounts.save': new Error('disk'), 'accounts.delete': new Error('nope') }
    page = await sheet(account())
    await page.press('Save')
    step('save failed')
    await page.press('Delete')
    await page.run(() => alerts.at(-1)!.buttons![1]!.onPress())
    step('delete failed')
    const { AccountInUseError } = await import('../mail/store.ts')
    h.fail['accounts.delete'] = new (AccountInUseError as new (m: string) => Error)('2 emails')
    await page.press('Delete')
    await page.run(() => alerts.at(-1)!.buttons![1]!.onPress())
    step('in use')
    h.fail = {}
    await page.press('Delete')
    await page.run(() => alerts.at(-1)!.buttons![1]!.onPress())
    step('deleted')
    done()
  })
})
