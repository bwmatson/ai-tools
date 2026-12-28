import { expect, test } from 'vitest'
import { verdict, type Score } from './evaluation.ts'

const score = (map50_95: number, classes: Record<string, number>): Score => ({
  map50_95, map50: map50_95, photos: 40,
  classes: Object.fromEntries(
    Object.entries(classes).map(([name, own]) => [
      name,
      { boxes: 9, map50_95: own, map50: own, threshold: 0.5, precision: 1, recall: 1, f1: 1 },
    ]),
  ),
})

test('a better model that lost a class says so', () => {
  const champion = { version: '1', ...score(0.5, { cat: 0.6, dog: 0.4 }) }

  expect(verdict({ new: score(0.6, { cat: 0.5, dog: 0.7 }), champion })).toBe(
    'Better than the champion, but worse at cat',
  )
  expect(verdict({ new: score(0.51, { cat: 0.6, dog: 0.41 }), champion })).toBe('About as good as the champion')
  expect(verdict({ new: score(0.3, { cat: 0.3, dog: 0.3 }), champion })).toBe('Worse than the champion')
})

test('there is no verdict without a champion', () => {
  expect(verdict({ new: score(0.6, {}) })).toBe('')
})
