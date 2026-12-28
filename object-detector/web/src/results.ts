// What a search found, as it is shown and as it goes into a project.
// `by_words` and `by_examples` are a photo's places (0 first) in the two
// rankings, present when both kinds of search were made.
export type Match = {
  path: string
  score: number
  probability?: number
  by_words?: number
  by_examples?: number
}
export type Combine = 'either' | 'both'

export const SORTS = ['best match', 'weakest match', 'file name'] as const
export type Sort = (typeof SORTS)[number]

// The slider's positions cover probabilities from 0.01% to 100%, evenly by
// powers of ten: descriptions score far lower than plain names. 0 is off.
export const threshold = (position: number) => (position <= 0 ? 0 : 10 ** (position / 25 - 4))

export const percent = (p: number) =>
  p >= 0.1 ? `${Math.round(p * 100)}%` : p >= 0.001 ? `${(p * 100).toFixed(1)}%` : '<0.1%'

// The best `most` photos in all: the examples first, then matches. With two
// rankings, a photo matches one of them by being among its first `most`, and for
// the words also over the threshold. "either" needs one, "both" needs the two.
export function kept(
  found: Match[],
  examples: string[],
  most: number,
  atLeast: number,
  combine: Combine = 'either',
) {
  const others = found.filter((m) => !examples.includes(m.path))
  const wordy = (m: Match) => (m.probability ?? 1) >= atLeast
  const place = (m: Match) => {
    const words = wordy(m) ? m.by_words! : Infinity
    const like = m.by_examples!
    return combine === 'both' ? Math.max(words, like) : Math.min(words, like)
  }
  const matches = others.some((m) => m.by_words !== undefined)
    ? others.filter((m) => place(m) < most).sort((a, b) => place(a) - place(b))
    : others.filter(wordy)
  return matches.slice(0, Math.max(most - examples.length, 0))
}

export function sorted(matches: Match[], sort: Sort) {
  if (sort === 'weakest match') return [...matches].reverse()
  if (sort === 'file name') return [...matches].sort((a, b) => a.path.localeCompare(b.path))
  return matches
}
