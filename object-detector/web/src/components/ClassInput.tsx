import { useId, useState } from 'react'
import { complete, suggestions } from '../typeahead.ts'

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
        onKeyDown={(e) => {
          const chosen = offered[at]?.[0]
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault()
            const step = e.key === 'ArrowDown' ? 1 : -1
            if (offered.length) setAt((at + step + offered.length) % offered.length)
          } else if (e.key === 'Escape') setOpen(false)
          // Tab moves on as usual when there is nothing half typed to finish.
          else if (chosen && (e.key === 'Enter' || (e.key === 'Tab' && value.split(',').pop()!.trim()))) {
            e.preventDefault()
            take(chosen)
          } else if (e.key === 'Enter') {
            setOpen(false)
            onEnter()
          }
        }}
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
