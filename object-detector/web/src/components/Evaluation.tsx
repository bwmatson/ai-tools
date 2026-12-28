import { FEW_PHOTOS, verdict, type ClassScore, type Evaluated } from '../evaluation.ts'

const muted = 'text-stone-500 dark:text-stone-400'
const cell = 'px-2 py-1 text-left font-normal'

const percent = (value: number | null | undefined) =>
  value == null ? '–' : `${Math.round(value * 100)}%`

// A trained model class by class on the test photos, beside the champion.
export function Evaluation({ evaluation, version }: { evaluation: Evaluated; version: string }) {
  const { new: made, champion } = evaluation
  if (!made) return null
  // The champion's own value in brackets, where there is one.
  const both = (own: ClassScore, name: string, key: 'map50_95' | 'precision' | 'recall') =>
    `${percent(own[key])}${champion ? ` (${percent(champion.classes[name]?.[key])})` : ''}`
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold">On the test photos</h2>
      {champion && (
        <p>
          <strong>{verdict(evaluation)}.</strong> Version {version} scores {percent(made.map50_95)}, the
          champion (version {champion.version}) {percent(champion.map50_95)}, on {made.photos} photos
          neither was trained on.
        </p>
      )}
      {made.photos < FEW_PHOTOS && (
        <p role="note" className="rounded bg-amber-100 p-2 text-sm dark:bg-amber-950">
          Only {made.photos} test {made.photos === 1 ? 'photo' : 'photos'}: a few of them decide these
          numbers. Label more before relying on small differences.
        </p>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className={muted}>
            <tr>
              {['Class', 'Objects', 'Score', 'Boxes right', 'Objects found', 'From confidence'].map((title) => (
                <th key={title} className={cell}>
                  {title}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Object.entries(made.classes).map(([name, own]) => (
              <tr key={name} className="border-t border-stone-300 dark:border-stone-700">
                <th className={cell}>{name}</th>
                <td className={cell}>{own.boxes}</td>
                <td className={cell}>{both(own, name, 'map50_95')}</td>
                <td className={cell}>{both(own, name, 'precision')}</td>
                <td className={cell}>{both(own, name, 'recall')}</td>
                <td className={cell}>{percent(own.threshold)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className={`text-sm ${muted}`}>
        {champion && 'The champion is in brackets. '}Score is mAP50-95. Boxes right (precision) and
        objects found (recall) are at the confidence suggestions start from, chosen on the validation
        photos.
      </p>
    </section>
  )
}
