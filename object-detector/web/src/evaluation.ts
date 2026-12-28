// How a trained model did on the test photos, and the champion on the same ones.
export interface ClassScore {
  boxes: number
  map50_95: number | null
  map50: number | null
  threshold: number
  precision: number
  recall: number
  f1: number
}

export interface Score {
  map50_95: number
  map50: number
  photos: number
  classes: Record<string, ClassScore>
}

export interface Evaluated {
  new?: Score
  champion?: Score & { version: string }
}

// With fewer test photos than this, a few of them decide the numbers.
export const FEW_PHOTOS = 30
// Below this, a difference is as likely chance.
const SAME = 0.02

export const verdict = ({ new: made, champion }: Evaluated) => {
  if (!made || !champion) return ''
  const gain = made.map50_95 - champion.map50_95
  const worse = Object.entries(made.classes)
    .filter(([name, own]) => (own.map50_95 ?? 0) < (champion.classes[name]?.map50_95 ?? 0) - SAME)
    .map(([name]) => name)
  const overall =
    Math.abs(gain) < SAME
      ? 'About as good as the champion'
      : `${gain > 0 ? 'Better' : 'Worse'} than the champion`
  return worse.length && gain > -SAME ? `${overall}, but worse at ${worse.join(', ')}` : overall
}
