import { expect, test } from 'vitest'
import { fileStatus, isDraft, whyNot } from './drafts.ts'

const mine = {}
const suggested = { suggested: true }

test('a photo is a draft once a person has boxes on it, until confirmed', () => {
  expect(isDraft([], false, false)).toBe(false)
  expect(isDraft([suggested], false, false)).toBe(false)
  expect(isDraft([mine, suggested], false, false)).toBe(true)
  expect(isDraft([mine], true, true)).toBe(false)
})

test('emptying a confirmed photo is a draft too', () => {
  expect(isDraft([], false, true)).toBe(true)
  expect(whyNot([], false, true)).toBeUndefined()
})

test('a photo is not confirmed by mistake', () => {
  expect(whyNot([mine], false, false)).toBeUndefined()
  expect(whyNot([mine, suggested], false, false)).toMatch(/suggested/)
  expect(whyNot([], false, false)).toMatch(/No objects/)
  expect(whyNot([mine], true, true)).toMatch(/Already/)
})

test('file status', () => {
  const project = (coco: boolean) => ({
    saving: { to: { db: true, coco, yolo: false }, place: null },
  })
  const image = { revision: 2, written: 1, write_error: null }
  expect(fileStatus(project(false), image)).toBeUndefined()
  expect(fileStatus(project(true), { ...image, revision: 0, written: 0 })).toBeUndefined()
  expect(fileStatus(project(true), image)?.waiting).toBe(true)
  expect(fileStatus(project(true), { ...image, written: 2 })?.text).toBe('Files written')
  expect(fileStatus(project(true), { ...image, write_error: 'full' })?.text).toMatch(/full/)
})
