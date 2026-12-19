import type { Db } from '../db/db.ts'
import type { ReviewState } from '../review/state.ts'
import type { Session } from './machine.ts'

/** Everything needed to pick a session up again. */
export interface SavedSession {
  id: string
  eventId: string
  session: Session
  /** Each photo's pixel size by uri. */
  sizes: Record<string, { w: number; h: number }>
  review: ReviewState
  /** The address typed so far on the review screen. */
  email: string
}

/** The session in progress for each event: saved after every step, deleted when it ends. */
export class SessionStore {
  constructor(private readonly db: Db) {}

  async save(s: SavedSession, now: number): Promise<void> {
    const { id, eventId, ...state } = s
    await this.db.run(
      `INSERT INTO sessions (id, event_id, state, updated_at) VALUES (?, ?, ?, ?)
       ON CONFLICT(event_id) DO UPDATE SET id = excluded.id, state = excluded.state, updated_at = excluded.updated_at`,
      [id, eventId, JSON.stringify(state), now],
    )
  }

  async forEvent(eventId: string): Promise<SavedSession | null> {
    const row = await this.db.first<{ id: string; state: string }>('SELECT id, state FROM sessions WHERE event_id = ?', [eventId])
    return row ? { id: row.id, eventId, ...(JSON.parse(row.state) as Omit<SavedSession, 'id' | 'eventId'>) } : null
  }

  /** The event with the most recently updated unfinished session, if any. */
  async latestEventId(): Promise<string | null> {
    return (await this.db.first<{ event_id: string }>('SELECT event_id FROM sessions ORDER BY updated_at DESC LIMIT 1'))?.event_id ?? null
  }

  async delete(id: string): Promise<void> {
    await this.db.run('DELETE FROM sessions WHERE id = ?', [id])
  }
}
