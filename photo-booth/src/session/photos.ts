import { Directory, File, Paths } from 'expo-file-system'

const root = () => new Directory(Paths.document, 'sessions')

/**
 * Moves a photo from the camera's cache into the session's own folder, so it
 * survives the cache being cleared and an app restart (a session is never
 * lost to either).
 */
export function keepPhoto(fromUri: string, sessionId: string, frame: number): string {
  const dir = new Directory(root(), sessionId)
  dir.create({ intermediates: true, idempotent: true })
  const target = new File(dir, `frame-${frame}-${Date.now()}.jpg`)
  new File(fromUri).move(target)
  return target.uri
}

/** Deletes a session's photos (quit, or after sending). */
export function discardSession(sessionId: string) {
  const dir = new Directory(root(), sessionId)
  if (dir.exists) dir.delete()
}
