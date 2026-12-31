import type { Place, SaveTo } from '../api.ts'

const muted = 'text-stone-500 dark:text-stone-400'

export const somewhere = (to: SaveTo) => to.db || to.coco || to.yolo

// Where a project's boxes are kept. `place` is where its files would go.
export function SaveToBoxes({
  value,
  place,
  disabled,
  onChange,
}: {
  value: SaveTo
  place: Place | undefined | null
  disabled?: boolean
  onChange: (value: SaveTo) => void
}) {
  const base = place?.base ?? 'the folder'
  const rows: { key: keyof SaveTo; name: string; about: string }[] = [
    { key: 'coco', name: 'COCO', about: `${base}/annotations/confirmed.json, and draft.json` },
    { key: 'yolo', name: 'YOLO', about: `${base}/labels/, labels_draft/ and data.yaml` },
    { key: 'db', name: 'Database', about: "this app's own" },
  ]
  return (
    <ul className="space-y-1">
      {rows.map(({ key, name, about }) => (
        <li key={key}>
          <label className="flex flex-wrap items-baseline gap-2">
            <input
              type="checkbox"
              checked={value[key]}
              disabled={disabled}
              onChange={(e) => onChange({ ...value, [key]: e.target.checked })}
            />
            {name}
            <span className={`text-sm ${muted}`}>{about}</span>
          </label>
          {key !== 'db' && value[key] && !!place?.in_the_way?.[key].length && (
            <p role="alert" className="ml-6 text-sm text-red-700 dark:text-red-400">
              {base} already has {place.in_the_way[key].join(' and ')}, which this would replace. Move
              it away, or untick {name}.
            </p>
          )}
        </li>
      ))}
      <li className={`text-sm ${muted}`}>
        {!value.db && !value.coco && !value.yolo ? (
          <span role="alert" className="text-red-700 dark:text-red-400">
            Tick at least one.
          </span>
        ) : value.db ? (
          'The database has every box; the files are copies for other tools.'
        ) : (
          'Confirmed boxes are only in the files: moving or deleting those loses them, and the ' +
          "model's confidence in each box isn't kept. Drafts stay in the database."
        )}
      </li>
    </ul>
  )
}
