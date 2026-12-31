import { expect, test } from 'vitest'
import type { Project } from './api.ts'
import { whereabouts } from './modes.ts'

const project = (kind: string) =>
  ({ images: 638, done: 520, mode: { kind }, mode_images: 85, mode_done: 12 }) as Project

test('a photo is counted among those of the mode', () => {
  const around = { place: 3, previous: 1, next: 9 }
  expect(whereabouts(project('all'), around)).toBe('3 of 638 · 520 labelled')
  expect(whereabouts(project('label'), around)).toBe(
    '3 of 85 in this mode, 12 labelled · 638 in the project',
  )
})

test('one outside the mode says so', () => {
  const outside = { place: null, previous: null, next: 4 }
  expect(whereabouts(project('similar'), outside)).toMatch(/^not one of 85 in this mode/)
})

test('drafts are counted when there are any', () => {
  const around = { place: 3, previous: 1, next: 9 }
  const drafts = (n: number) => ({ ...project('all'), drafts: n })
  expect(whereabouts(drafts(2), around)).toBe('3 of 638 · 520 labelled, 2 in draft')
  expect(whereabouts(drafts(0), around)).not.toMatch(/draft/)
})
