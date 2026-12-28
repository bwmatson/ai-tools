// Completing the last of a comma separated list.
export function suggestions(text: string, known: [string, number][]) {
  const parts = text.split(',')
  const typing = parts.pop()!.trim().toLowerCase()
  const have = new Set(parts.map((p) => p.trim().toLowerCase()))
  return known.filter(([name]) => !have.has(name.toLowerCase()) && name.toLowerCase().includes(typing) && name.toLowerCase() !== typing).slice(0, 8)
}

export function complete(text: string, name: string) {
  const before = text.split(',').slice(0, -1).map((p) => p.trim())
  return [...before, name].join(', ')
}
