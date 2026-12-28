import { expect, test } from 'vitest'
import { moved, parseRoute, withFilters, withProject } from './route.ts'

test('the project filter lives in the address', () => {
  expect(parseRoute(withProject('#/jobs', 10))).toEqual({ path: '#/jobs', project: 10 })
  expect(parseRoute(withFilters('#/jobs', { project: 10, kind: 'tune' }))).toEqual({
    path: '#/jobs',
    project: 10,
    kind: 'tune',
  })
  expect(withFilters('#/jobs', {})).toBe('#/jobs')
  expect(parseRoute(withProject('#/models', undefined))).toEqual({ path: '#/models', project: undefined })
  expect(parseRoute('')).toEqual({ path: '#/', project: undefined })
  expect(parseRoute('#/jobs?project=nonsense').project).toBeUndefined()
})

test('the old model page leads to Models', () => {
  expect(moved('#/project/8/model')).toBe('#/models?project=8')
  expect(moved('#/project/8/3')).toBeUndefined()
})
