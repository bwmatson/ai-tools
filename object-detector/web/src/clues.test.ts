import { expect, test } from 'vitest'
import { stateOf, unsettled } from './clues.ts'

const clue = (class_name: string | null) => ({ class_name, labels: ['x'], sources: [''] })
const cat = { class_name: 'cat' }
const maybe = { class_name: 'cat', suggested: true }

test('what settles a label', () => {
  expect(stateOf(clue('cat'), [], [])).toBe('missing')
  expect(stateOf(clue('cat'), [maybe], [])).toBe('suggested')
  expect(stateOf(clue('cat'), [maybe, cat], [])).toBe('boxed')
  expect(stateOf(clue('cat'), [maybe], ['cat'])).toBe('absent')
  expect(stateOf(clue('cat'), [cat], ['cat'])).toBe('boxed')
  expect(stateOf(clue(null), [cat], [])).toBe('other')
})

test('what is said before confirming', () => {
  const clues = [clue('cat'), clue('dog'), clue('eel'), clue(null)]
  expect(unsettled(clues, [cat], ['eel'])).toEqual(['dog'])
})
