import { Directory, File, Paths } from 'expo-file-system'
import type { TemplateFiles } from './store.ts'

const dir = () => new Directory(Paths.document, 'templates')
const fileFor = (eventId: string) => new File(dir(), `${eventId}.png`)

/** Each event's template copy, at <documents>/templates/<eventId>.png. */
export const templateFiles: TemplateFiles = {
  async store(fromUri, eventId) {
    const target = fileFor(eventId)
    if (fromUri === target.uri) return target.uri // already the event's own copy
    dir().create({ intermediates: true, idempotent: true })
    if (target.exists) target.delete()
    await new File(fromUri).copy(target)
    return target.uri
  },
  async remove(eventId) {
    const target = fileFor(eventId)
    if (target.exists) target.delete()
  },
}
