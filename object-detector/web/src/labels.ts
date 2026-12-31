import type { LabelSummary } from './api.ts'

// An image-level label is `category:name`, or a bare name. As src/labels.py splits it.
export function splitLabel(label: string): [category: string, name: string] {
  const colon = label.indexOf(':')
  const category = label.slice(0, colon).trim()
  const name = label.slice(colon + 1).trim()
  return colon > 0 && category && name && !name.startsWith('//') ? [category, name] : ['', label]
}

export const nameOf = (label: string) => splitLabel(label)[1]

// The labels by category, those without one first.
export function grouped(labels: [string, number][]): [string, [string, number][]][] {
  const found = new Map<string, [string, number][]>()
  for (const item of labels) {
    const [category] = splitLabel(item[0])
    found.set(category, [...(found.get(category) ?? []), item])
  }
  return [...found].sort(([a], [b]) => a.localeCompare(b))
}

// Only the labels that may be classes: context and ignored categories left out.
export const boxable = (summary: LabelSummary, uses: LabelSummary['uses']): LabelSummary => ({
  ...summary,
  labels: summary.labels.filter(([label]) => {
    const [category] = splitLabel(label)
    return !category || (uses?.[category] ?? 'box') === 'box'
  }),
})
