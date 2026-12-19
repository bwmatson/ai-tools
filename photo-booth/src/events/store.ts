/**
 * Saved events: their settings in the `events` table, and each event's own copy
 * of its template PNG (templates/<id>.png), so a previous event still opens
 * after the original file is gone.
 */
import type { Db } from '../db/db.ts'
import type { EventConfig, EventSettings } from './config.ts'

/** Where template copies live. On the device: files.ts (expo-file-system). */
export interface TemplateFiles {
  /** Copies the PNG at `fromUri` to the event's own file; returns its URI. */
  store(fromUri: string, eventId: string): Promise<string>
  /** Removes the event's copy, if any. */
  remove(eventId: string): Promise<void>
}

interface Row {
  id: string
  name: string
  settings: string
  created_at: number
  last_used_at: number
}

function fromRow(row: Row): EventConfig {
  const settings = JSON.parse(row.settings) as EventSettings
  return { ...settings, name: row.name, id: row.id, createdAt: row.created_at, lastUsedAt: row.last_used_at }
}

export class EventStore {
  constructor(
    private readonly db: Db,
    private readonly files: TemplateFiles,
    private readonly newId: () => string,
  ) {}

  /** Every event, the most recently used first. */
  async list(): Promise<EventConfig[]> {
    const rows = await this.db.all<Row>('SELECT * FROM events ORDER BY last_used_at DESC, created_at DESC')
    return rows.map(fromRow)
  }

  async get(id: string): Promise<EventConfig | null> {
    const row = await this.db.first<Row>('SELECT * FROM events WHERE id = ?', [id])
    return row ? fromRow(row) : null
  }

  private async byName(name: string): Promise<EventConfig | null> {
    const row = await this.db.first<Row>('SELECT * FROM events WHERE name = ? COLLATE NOCASE', [name.trim()])
    return row ? fromRow(row) : null
  }

  /**
   * Saves settings as the event of that name: updates it if one exists (names
   * ignore case), otherwise creates a new event. So renaming a selected event
   * saves a new one and leaves the original as it was. Marks it used `now`.
   */
  async save(settings: EventSettings, now: number): Promise<EventConfig> {
    const name = settings.name.trim()
    if (!name) throw new Error('An event needs a name')
    const existing = await this.byName(name)
    const id = existing?.id ?? this.newId()
    let template = settings.template
    if (template) {
      const file = await this.files.store(template.file, id)
      template = { ...template, file }
    }
    const json = JSON.stringify({ ...settings, name, template })
    if (existing) {
      await this.db.run('UPDATE events SET name = ?, settings = ?, last_used_at = ? WHERE id = ?', [name, json, now, id])
    } else {
      await this.db.run('INSERT INTO events (id, name, settings, created_at, last_used_at) VALUES (?, ?, ?, ?, ?)', [
        id,
        name,
        json,
        now,
        now,
      ])
    }
    return (await this.get(id))!
  }

  /**
   * A new event with every setting of `id`, the template copied too, under
   * `name` (which no event may have). It's created as used just now, so it
   * comes first in the list.
   */
  async duplicate(id: string, name: string, now: number): Promise<EventConfig> {
    const source = await this.get(id)
    if (!source) throw new Error('No such event')
    if (await this.byName(name)) throw new Error(`An event called "${name.trim()}" already exists`)
    const { id: _id, createdAt: _c, lastUsedAt: _l, ...settings } = source
    return this.save({ ...settings, name }, now)
  }

  async delete(id: string): Promise<void> {
    await this.db.run('DELETE FROM events WHERE id = ?', [id])
    await this.files.remove(id)
  }
}
