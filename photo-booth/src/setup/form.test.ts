import { describe, expect, it } from 'vitest'
import { DEFAULT_SETTINGS, type EventConfig } from '../events/config.ts'
import { initialForm, reduceForm } from './form.ts'

const template = { file: 'f', name: 't.png', width: 10, height: 10, detectMode: 'alpha' as const, frames: [] }
const event: EventConfig = {
  ...DEFAULT_SETTINGS,
  id: 'ev1',
  name: 'Smith Wedding',
  template,
  countdownSeconds: 8,
  subject: 'Hi',
  createdAt: 1,
  lastUsedAt: 2,
}

describe('reduceForm', () => {
  it('opens on the last event used, or a blank one', () => {
    expect(initialForm(event)).toMatchObject({ selectedId: 'ev1', settings: { name: 'Smith Wedding' } })
    expect(initialForm(null)).toEqual({ selectedId: null, settings: DEFAULT_SETTINGS })
  })

  it('fills every field from a previous event', () => {
    const form = reduceForm(initialForm(null), { type: 'select', event })

    expect(form.selectedId).toBe('ev1')
    expect(form.settings).toMatchObject({ name: 'Smith Wedding', template, countdownSeconds: 8, subject: 'Hi' })
    expect(form.settings).not.toHaveProperty('id')
  })

  it('starts a new event from the last one’s settings, without its name or template', () => {
    const form = reduceForm(initialForm(event), { type: 'new', lastUsed: event })

    expect(form).toMatchObject({ selectedId: null, settings: { name: '', template: null, countdownSeconds: 8, subject: 'Hi' } })
  })

  it('keeps the countdown while manual mode is chosen, so switching back restores it', () => {
    let form = initialForm(event)
    form = reduceForm(form, { type: 'patch', patch: { mode: 'manual' } })
    form = reduceForm(form, { type: 'patch', patch: { mode: 'countdown' } })

    expect(form.settings.countdownSeconds).toBe(8)
  })
})
