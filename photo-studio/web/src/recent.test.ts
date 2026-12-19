import { describe, expect, it } from 'vitest'
import { MAX_RECENT, mergeRecent, withoutRecent, type RecentTemplate } from './recent.ts'

const item = (name: string, usedAt: number, size = 10): RecentTemplate => ({
  id: `${name}-${usedAt}`,
  name,
  blob: new Blob([new Uint8Array(size)]),
  rects: [],
  templateOnTop: true,
  usedAt,
})

describe('mergeRecent', () => {
  it('puts the newest first and keeps only the last three', () => {
    let list: RecentTemplate[] = []
    for (const [i, name] of ['a', 'b', 'c', 'd'].entries()) list = mergeRecent(list, item(name, i))

    expect(list.map((r) => r.name)).toEqual(['d', 'c', 'b'])
    expect(list).toHaveLength(MAX_RECENT)
  })

  it('moves a template used again to the front instead of listing it twice', () => {
    const list = mergeRecent([item('b', 2), item('a', 1)], item('a', 3))

    expect(list.map((r) => r.name)).toEqual(['a', 'b'])
    expect(list[0].usedAt).toBe(3)
  })

  it('treats the same name with a different size as a different template', () => {
    const list = mergeRecent([item('a', 1, 10)], item('a', 2, 20))

    expect(list).toHaveLength(2)
  })
})

describe('withoutRecent', () => {
  it('drops only the template with that id', () => {
    const list = [item('c', 3), item('b', 2), item('a', 1)]

    expect(withoutRecent(list, 'b-2').map((r) => r.name)).toEqual(['c', 'a'])
  })
})
