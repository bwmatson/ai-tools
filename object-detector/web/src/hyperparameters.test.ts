import { expect, test } from 'vitest'
import { bestTrial, type Trial } from './hyperparameters.ts'

const trial = (score: number | null): Trial => ({ score, seconds: 1, error: null, settings: null })

test('the best trial is the highest score, and a failed one never is', () => {
  expect(bestTrial([trial(null), trial(0.4), trial(0.7), trial(0.7)])).toBe(2)
  expect(bestTrial([trial(null)])).toBeUndefined()
})
