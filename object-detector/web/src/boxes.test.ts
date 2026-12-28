import { describe, expect, it, test } from 'vitest'
import { asShown, hit, indexOver, toAnnotation, toBoxes, accepted, withClass } from './boxes.ts'

const image = { width: 100, height: 50 }
const box = { class_name: 'cat', x: 10, y: 10, width: 20, height: 10 }

describe('boxes', () => {
  it('come back from Annotorious as they went in', () => {
    expect(toBoxes([toAnnotation(box, 'a')], image, 'dog')).toEqual([box])
  })

  it('are picked by a click, the smallest first', () => {
    const outer = toAnnotation({ ...box, x: 0, y: 0, width: 90, height: 45 }, 'outer')
    const inner = toAnnotation(box, 'inner')

    expect(hit([outer, inner], 15, 15)?.id).toBe('inner')
    expect(hit([outer, inner], 80, 40)?.id).toBe('outer')
    expect(hit([outer, inner], 99, 49)).toBeUndefined()
  })

  it('are cut to the image', () => {
    const over = toAnnotation({ ...box, x: -5, width: 500 }, 'a')

    expect(toBoxes([over], image, 'cat')).toEqual([{ ...box, x: 0, width: 100 }])
  })

  it('take the current class when newly drawn, and drop slips', () => {
    const drawn = { ...toAnnotation(box, 'a'), bodies: [] }
    const slip = toAnnotation({ ...box, width: 1 }, 'b')

    expect(toBoxes([drawn, slip], image, 'dog')).toEqual([{ ...box, class_name: 'dog' }])
  })
})

it("reads a model's box as the canvas would report it, mark included", () => {
  const found = { class_name: 'cat', x: 10.4, y: 5.6, width: 20.2, height: 10, suggested: true }
  expect(asShown([found], { width: 100, height: 100 })).toEqual([
    { class_name: 'cat', x: 10, y: 6, width: 21, height: 10, suggested: true },
  ])
})

test('a suggestion stays one through changes until accepted', () => {
  const found = { class_name: 'cat', x: 1, y: 2, width: 30, height: 20, suggested: true }
  const size = { width: 100, height: 100 }

  const relabelled = withClass(toAnnotation(found, 'a'), 'dog')

  expect(toBoxes([relabelled], size, '')).toEqual([{ ...found, class_name: 'dog' }])
  expect(toBoxes([accepted(relabelled)], size, '')[0].suggested).toBeUndefined()
})

test('the box in doubt is the one mostly over the place', () => {
  const place = { x: 0, y: 0, width: 20, height: 20 }
  const boxes = [
    { x: 60, y: 0, width: 20, height: 20 },
    { x: 1, y: 1, width: 20, height: 20 },
    { x: 0, y: 0, width: 200, height: 200 },
  ]

  expect(indexOver(place, boxes)).toBe(1)
  expect(indexOver(place, [boxes[0]!, boxes[2]!])).toBe(-1)
  expect(indexOver(place, [])).toBe(-1)
})
