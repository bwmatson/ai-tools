import { expect, test } from 'vitest'
import { themeFrom } from './theme.ts'

test('dark is the default, and light is remembered', () => {
  expect(themeFrom(null)).toBe('dark')
  expect(themeFrom('something else')).toBe('dark')
  expect(themeFrom('light')).toBe('light')
})
