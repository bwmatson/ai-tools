import { describe, expect, it } from 'vitest'
import { boxable, grouped, splitLabel } from './labels.ts'

describe('labels', () => {
  it('splits a category from its name, and leaves an address whole', () => {
    expect(splitLabel('animal:great_white')).toEqual(['animal', 'great_white'])
    expect(splitLabel('shark')).toEqual(['', 'shark'])
    expect(splitLabel('https://example.com')).toEqual(['', 'https://example.com'])
    expect(splitLabel('meta:')).toEqual(['', 'meta:'])
  })

  it('groups by category, bare labels first', () => {
    expect(grouped([['meta:x', 1], ['cat', 2], ['animal:dog', 3]]).map(([c]) => c)).toEqual(['', 'animal', 'meta'])
  })

  it('offers as classes only what may be boxed', () => {
    const summary = {
      images: 1,
      with_labels: 1,
      unreadable: 0,
      sources: [],
      labels: [['meta:x', 1], ['junk:y', 1], ['animal:dog', 1], ['cat', 1]] as [string, number][],
      uses: { meta: 'context', junk: 'ignore', animal: 'box' } as const,
    }
    expect(boxable(summary, summary.uses).labels.map(([l]) => l)).toEqual(['animal:dog', 'cat'])
  })
})
