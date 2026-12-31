import { expect, test } from 'vitest'
import { countsAt, shownAt, withChoices, type TrialBox } from './trial.ts'

const box = (class_name: string, score: number): TrialBox => ({
  class_name, score, x: 0, y: 0, width: 5, height: 5,
})

test('each class is shown from its own threshold up', () => {
  const boxes = [box('cat', 0.4), box('cat', 0.6), box('dog', 0.4), box('gone', 0.9)]
  const thresholds = { cat: 0.5, dog: 0.4 }

  expect(shownAt(boxes, thresholds)).toEqual([boxes[1], boxes[2]])
  expect(countsAt([{ position: 0, width: 9, height: 9, boxes }], thresholds)).toEqual({ cat: 1, dog: 1 })
})

test("saving one model's thresholds keeps the others'", () => {
  const hints = { cat: { prompt: 'old', thresholds: { owlv2: 0.3, 'champion-2': 0.7 }, aliases: ['kitty'] } }

  expect(withChoices(hints, ['cat', 'dog'], { cat: 'a tabby' }, 'owlv2', { cat: 0.45 })).toEqual({
    cat: { prompt: 'a tabby', thresholds: { owlv2: 0.45, 'champion-2': 0.7 }, aliases: ['kitty'] },
    dog: { prompt: '', thresholds: {}, aliases: [] },
  })
})
