/**
 * The useful part of a send error. Expo wraps the Kotlin exception's text in
 * "Call to function 'Smtp.send' has been rejected.\n→ Caused by: <real text>".
 */
export function errorDetail(e: unknown): string {
  const text = e instanceof Error ? e.message : String(e)
  const cause = /Caused by:\s*([\s\S]*)$/.exec(text)
  return (cause ? cause[1]! : text).trim()
}
