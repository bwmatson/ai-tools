import { useId, useState, type KeyboardEvent } from 'react'
import { complete, suggestions } from '../typeahead.ts'

// Tab moves on as usual when there is nothing half typed to finish.
const takes = (key: string, value: string) => key === 'Enter' || (key === 'Tab' && !!value.split(',').pop()!.trim())

// What a key does to the list on offer, `at` being the one marked.
function onKey(
  e: KeyboardEvent,
  { offered, at, value }: { offered: [string, number][]; at: number; value: string },
  act: { mark: (at: number) => void; close: () => void; take: (name: string) => void; enter: () => void },
) {
  const chosen = offered[at]?.[0]
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    const step = e.key === 'ArrowDown' ? 1 : -1
    if (offered.length) act.mark((at + step + offered.length) % offered.length)
  } else if (e.key === 'Escape') act.close()
  else if (chosen && takes(e.key, value)) {
    e.preventDefault()
    act.take(chosen)
  } else if (e.key === 'Enter') {
    act.close()
    act.enter()
  }
}

// A comma separated list of classes, offering the known ones as you type.
export function ClassInput({
  label,
  value,
  known,
  placeholder,
  onChange,
  onEnter,
}: {
  label: string
  value: string
  known: [string, number][]
  placeholder: string
  onChange: (value: string) => void
  onEnter: () => void
}) {
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState(0)
  const offered = open ? suggestions(value, known) : []
  const list = useId()
  const take = (name: string) => {
    onChange(complete(value, name))
    setAt(0)
  }

  return (
    <div className="relative grow">
      <input
        role="combobox"
        aria-expanded={offered.length > 0}
        aria-controls={list}
        aria-label={label}
        autoComplete="off"
        className="w-full rounded border border-stone-300 bg-white px-2 py-1 dark:border-stone-600 dark:bg-stone-800"
        placeholder={placeholder}
        value={value}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onChange={(e) => {
          onChange(e.target.value)
          setOpen(true)
          setAt(0)
        }}
        onKeyDown={(e) =>
          onKey(e, { offered, at, value }, { mark: setAt, close: () => setOpen(false), take, enter: onEnter })
        }
      />
      {offered.length > 0 && (
        <ul
          id={list}
          role="listbox"
          className="absolute z-10 mt-1 w-full rounded border border-stone-300 bg-white shadow dark:border-stone-600 dark:bg-stone-800"
        >
          {offered.map(([name, count], i) => (
            <li
              key={name}
              role="option"
              aria-selected={i === at}
              className={`flex cursor-pointer justify-between px-2 py-1 ${i === at ? 'bg-stone-200 dark:bg-stone-700' : ''}`}
              // Before the input loses focus and closes the list.
              onMouseDown={(e) => {
                e.preventDefault()
                take(name)
              }}
              onMouseEnter={() => setAt(i)}
            >
              <span>{name}</span>
              <span className="text-stone-500 dark:text-stone-400">{count} photos</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
