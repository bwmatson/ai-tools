import { useState } from 'react'
import { api } from '../api.ts'
import { colourOf } from '../colours.ts'
import { countsAt, shownAt, type TrialResult } from '../trial.ts'

// A few photos with what a model found on them, and a slider for each class to
// choose the least confidence to suggest a box at.
export function Trial({
  projectId,
  classes,
  result,
  thresholds,
  onThreshold,
}: {
  projectId: number
  classes: string[]
  result: TrialResult
  thresholds: Record<string, number>
  onThreshold: (name: string, value: number) => void
}) {
  const [large, setLarge] = useState<number>()
  const counts = countsAt(result.trial, thresholds)
  return (
    <div className="space-y-3">
      <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
        {classes
          .filter((name) => name in thresholds)
          .map((name) => (
            <li key={name}>
              <label className="flex items-center gap-2 text-sm">
                <span className="w-28 truncate pl-2" style={{ borderLeft: `6px solid ${colourOf(classes, name)}` }}>
                  {name}
                </span>
                <input
                  className="grow"
                  type="range"
                  aria-label={`least confidence for ${name}`}
                  min={result.floor}
                  max={0.95}
                  step={0.01}
                  value={thresholds[name]}
                  onChange={(e) => onThreshold(name, Number(e.target.value))}
                />
                <span className="w-24 text-stone-500 dark:text-stone-400">
                  {Math.round(thresholds[name] * 100)}% · {counts[name] ?? 0}
                </span>
              </label>
            </li>
          ))}
      </ul>
      <ul className={`grid gap-2 ${large === undefined ? 'grid-cols-2 sm:grid-cols-3' : 'grid-cols-1'}`}>
        {result.trial
          .filter((photo) => large === undefined || photo.position === large)
          .map((photo) => (
            <li key={photo.position}>
              <button
                className="relative block w-full"
                aria-label={`photo ${photo.position + 1}, ${large === undefined ? 'larger' : 'smaller'}`}
                onClick={() => setLarge(large === undefined ? photo.position : undefined)}
              >
                <img
                  className="block w-full rounded"
                  loading="lazy"
                  style={{ aspectRatio: `${photo.width} / ${photo.height}` }}
                  src={api.imageUrl(projectId, photo.position)}
                  alt=""
                />
                <svg className="absolute inset-0 h-full w-full" viewBox={`0 0 ${photo.width} ${photo.height}`}>
                  {shownAt(photo.boxes, thresholds).map((box, i) => (
                    <rect
                      key={i}
                      x={box.x}
                      y={box.y}
                      width={box.width}
                      height={box.height}
                      fill="none"
                      stroke={colourOf(classes, box.class_name)}
                      strokeWidth={2.5}
                      vectorEffect="non-scaling-stroke"
                    >
                      <title>{`${box.class_name} ${Math.round(box.score * 100)}%`}</title>
                    </rect>
                  ))}
                </svg>
              </button>
            </li>
          ))}
      </ul>
    </div>
  )
}
