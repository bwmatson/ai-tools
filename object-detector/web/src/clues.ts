import type { Clue } from './api.ts'

export const ADDED_HERE = 'added here'

export type ClueState = 'boxed' | 'suggested' | 'absent' | 'missing' | 'other'

// How far a clue is settled. A box a person has comes before what they said.
export function stateOf(
  clue: Clue,
  boxes: { class_name?: string; suggested?: boolean }[],
  absent: string[],
): ClueState {
  if (clue.class_name === null) return 'other'
  const there = boxes.filter((b) => b.class_name === clue.class_name)
  if (there.some((b) => !b.suggested)) return 'boxed'
  if (absent.includes(clue.class_name)) return 'absent'
  return there.length > 0 ? 'suggested' : 'missing'
}

// Classes the labels name that nothing settles yet, to say before confirming.
export const unsettled = (
  clues: Clue[],
  boxes: { class_name?: string; suggested?: boolean }[],
  absent: string[],
) =>
  clues.flatMap((c) =>
    c.class_name !== null && ['missing', 'suggested'].includes(stateOf(c, boxes, absent))
      ? [c.class_name]
      : [],
  )
