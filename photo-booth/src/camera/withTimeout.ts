/** `p`, or a rejection after `ms`: a camera that never answers must not hold anything up. */
export function withTimeout<T>(p: Promise<T> | undefined, ms: number): Promise<T | undefined> {
  if (!p) return Promise.resolve(undefined)
  return new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error(`no answer from the camera in ${ms / 1000} s`)), ms)
    p.then(
      (v) => {
        clearTimeout(t)
        resolve(v)
      },
      (e: unknown) => {
        clearTimeout(t)
        reject(e instanceof Error ? e : new Error(String(e)))
      },
    )
  })
}

export const CAPTURE_TIMEOUT_MS = 10_000
