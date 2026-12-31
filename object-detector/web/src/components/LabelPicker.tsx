import { useState } from 'react'
import type { LabelSummary } from '../api.ts'
import { button, input, primary } from '../styles.ts'
import { toggle } from '../toggle.ts'

// Labels to tick, with how many photos carry each, and the sources they are read from.
export function LabelPicker({
  summary,
  sources,
  onSources,
  labels,
  onLabels,
}: {
  summary: LabelSummary
  sources: string[]
  onSources: (sources: string[]) => void
  labels: string[]
  onLabels: (labels: string[]) => void
}) {
  const [search, setSearch] = useState('')
  const shown = summary.labels.filter(([label]) => label.toLowerCase().includes(search.toLowerCase()))
  return (
    <div className="space-y-2">
      <p className="text-stone-500 dark:text-stone-400">
        {summary.with_labels} of {summary.images} images have labels
        {summary.unreadable > 0 && `; ${summary.unreadable} label files could not be read`}.
      </p>
      {summary.sources.some(Boolean) && (
        <div className="flex flex-wrap gap-3">
          Sources:
          {summary.sources.map((source) => (
            <label key={source}>
              <input
                type="checkbox"
                checked={sources.includes(source)}
                onChange={() => onSources(toggle(sources, source))}
              />{' '}
              {source || '(none)'}
            </label>
          ))}
          <span className="text-stone-500 dark:text-stone-400">none ticked means all</span>
        </div>
      )}
      <input
        className={input}
        placeholder="Search labels"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />
      <div className="flex max-h-60 flex-wrap gap-2 overflow-auto">
        {shown.map(([label, count]) => (
          <button
            key={label}
            aria-pressed={labels.includes(label)}
            className={labels.includes(label) ? primary : button}
            onClick={() => onLabels(toggle(labels, label))}
          >
            {label} ({count})
          </button>
        ))}
      </div>
    </div>
  )
}
