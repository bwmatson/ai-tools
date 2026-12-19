/** Setup's form: the settings being edited and which saved event they came from. */
import { newEventSettings, settingsOf, type EventConfig, type EventSettings, type TemplateInfo } from '../events/config.ts'

export interface SetupForm {
  settings: EventSettings
  /** The saved event the form was filled from; null for a new event. */
  selectedId: string | null
}

export type SetupAction =
  | { type: 'select'; event: EventConfig }
  | { type: 'new'; lastUsed: EventConfig | null }
  | { type: 'patch'; patch: Partial<Omit<EventSettings, 'template'>> }
  | { type: 'template'; template: TemplateInfo | null }
  | { type: 'saved'; event: EventConfig }

export function initialForm(lastUsed: EventConfig | null): SetupForm {
  return lastUsed ? { settings: settingsOf(lastUsed), selectedId: lastUsed.id } : { settings: newEventSettings(null), selectedId: null }
}

export function reduceForm(form: SetupForm, a: SetupAction): SetupForm {
  switch (a.type) {
    case 'select':
      return { settings: settingsOf(a.event), selectedId: a.event.id }
    case 'new':
      return { settings: newEventSettings(a.lastUsed ? settingsOf(a.lastUsed) : null), selectedId: null }
    case 'patch':
      // Switching to manual hides the countdown setting but keeps its value.
      return { ...form, settings: { ...form.settings, ...a.patch } }
    case 'template':
      return { ...form, settings: { ...form.settings, template: a.template } }
    case 'saved':
      return { settings: settingsOf(a.event), selectedId: a.event.id }
  }
}
