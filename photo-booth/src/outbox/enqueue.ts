import { File, Paths } from 'expo-file-system'
import { composePicture } from '../review/compose.ts'
import type { ReviewState } from '../review/state.ts'

/**
 * Renders the guest's picture into the outbox folder, where it waits to be
 * sent. (Step 7 adds the queue row and the sender around this.)
 */
export async function renderForOutbox(review: ReviewState, templateUri: string, id: string): Promise<string> {
  return composePicture(review, templateUri, new File(Paths.document, 'outbox', `${id}.jpg`))
}
