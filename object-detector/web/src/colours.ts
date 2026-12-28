export const colours = ['#e11d48', '#2563eb', '#16a34a', '#d97706', '#9333ea', '#0891b2', '#db2777', '#65a30d'] as const

// A class's colour, by its place in the project's list.
export const colourOf = (classes: string[], name: string | undefined) =>
  colours[Math.max(classes.indexOf(name ?? ''), 0) % colours.length]
