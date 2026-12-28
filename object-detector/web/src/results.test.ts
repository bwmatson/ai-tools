import { expect, test } from 'vitest'
import { kept, sorted, threshold } from './results.ts'

const found = [
  { path: 'c', score: 3, probability: 0.9 },
  { path: 'a', score: 2, probability: 0.05 },
  { path: 'b', score: 1, probability: 0.0005 },
]

test('the cap counts the examples, and weak matches are dropped', () => {
  expect(kept(found, ['x'], 3, 0).map((m) => m.path)).toEqual(['c', 'a'])
  expect(kept(found, [], 10, 0.01).map((m) => m.path)).toEqual(['c', 'a'])
  expect(threshold(0)).toBe(0)
  expect(threshold(50)).toBeCloseTo(0.01)
})

test('sorting leaves what was found alone', () => {
  expect(sorted(found, 'file name').map((m) => m.path)).toEqual(['a', 'b', 'c'])
  expect(sorted(found, 'weakest match')[0].path).toBe('b')
  expect(found[0].path).toBe('c')
})

test('either takes what is high in one ranking, both only what is high in each', () => {
  const two = [
    { path: 'words', score: 0, probability: 0.9, by_words: 0, by_examples: 9 },
    { path: 'each', score: 0, probability: 0.5, by_words: 1, by_examples: 1 },
    { path: 'like', score: 0, probability: 0.001, by_words: 9, by_examples: 0 },
  ]
  const paths = (combine: 'either' | 'both', atLeast = 0) =>
    kept(two, [], 2, atLeast, combine).map((m) => m.path)

  expect(paths('either')).toEqual(['words', 'like'])
  expect(paths('both')).toEqual(['each'])
  // Under the threshold a photo no longer counts as matching the words.
  expect(paths('either', 0.6)).toEqual(['words', 'like'])
  expect(paths('both', 0.6)).toEqual([])
})
