import { expect, it } from 'vitest'
import { readiness } from './readiness.ts'

it('is grey below the minimum, then goes from yellow to red', () => {
  expect(readiness(0)).toEqual({ share: 0, colour: '#a8a29e', text: '50 more to reach the minimum' })
  expect(readiness(50).colour).toBe('hsl(50 90% 50%)')
  expect(readiness(125).colour).toBe('hsl(25 90% 50%)')
  expect(readiness(500)).toEqual({ share: 1, colour: 'hsl(0 90% 50%)', text: 'plenty' })
})
