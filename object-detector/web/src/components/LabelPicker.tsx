import { useState } from 'react'
import type { LabelSummary } from '../api.ts'
import { button, input, primary } from '../styles.ts'
import { toggle } from '../toggle.ts'
import { grouped, nameOf } from '../labels.ts'

// Labels to tick, with how many photos carry each, and the sources they are read from.
export function LabelPicker({
  summary,
  sources,
  onSources,
  labels,
  onLabels,
  chosenAs = (label) => label,
}: {
  summary: LabelSummary
  sources: string[]
  onSources: (sources: string[]) => void
  labels: string[]
  onLabels: (labels: string[]) => void
  // What choosing a label puts in `labels`.
  chosenAs?: (label: string) => string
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
      <div className="max-h-60 space-y-2 overflow-auto">
        {grouped(shown).map(([category, found]) => (
          <div key={category} role="group" aria-label={category || 'No category'} className="flex flex-wrap items-baseline gap-2">
            {category && <span className="text-sm text-stone-500 dark:text-stone-400">{category}</span>}
            {found.map(([label, count]) => (
              <button
                key={label}
                aria-pressed={labels.includes(chosenAs(label))}
                className={labels.includes(chosenAs(label)) ? primary : button}
                onClick={() => onLabels(toggle(labels, chosenAs(label)))}
              >
                {nameOf(label)} ({count})
              </button>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
