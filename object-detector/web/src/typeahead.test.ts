import { expect, test } from 'vitest'
import { complete, suggestions } from './typeahead.ts'

const known: [string, number][] = [['fish', 9], ['starfish', 4], ['shark', 2]]

test('the last name is completed, and those already listed are not offered again', () => {
  expect(suggestions('fi', known).map(([n]) => n)).toEqual(['fish', 'starfish'])
  expect(suggestions('fish, ', known).map(([n]) => n)).toEqual(['starfish', 'shark'])
  expect(suggestions('starfish', known)).toEqual([])
  expect(complete('fish, sta', 'starfish')).toBe('fish, starfish')
})
