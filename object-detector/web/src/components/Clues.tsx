import type { Clue } from '../api.ts'
import type { Box } from '../boxes.ts'
import { ADDED_HERE, stateOf } from '../clues.ts'
import { nameOf } from '../labels.ts'
import { muted } from '../styles.ts'

const small = 'rounded border border-stone-300 px-1 text-sm hover:bg-stone-200 dark:border-stone-600 dark:hover:bg-stone-700'
const SAYS = { boxed: '✓ boxed', suggested: 'suggested', absent: 'not there', missing: 'no box yet', other: '' }

// What the photo's own labels say is on it, and what has been made of each.
export function Clues({
  clues,
  context,
  boxes,
  absent,
  classes,
  colour,
  onDraw,
  onShow,
  onAbsent,
  onAdd,
  onForget,
  onClass,
  onAlias,
}: {
  clues: Clue[]
  // Labels that say something of the whole photo: nothing to do about them.
  context: string[]
  boxes: Box[]
  absent: string[]
  classes: string[]
  colour: (name: string | undefined) => string
  onDraw: (name: string) => void
  // The box at this place in the list.
  onShow: (index: number) => void
  onAbsent: (name: string, absent: boolean) => void
  // A person says the class is there somewhere, or takes that back.
  onAdd: (name: string) => void
  onForget: (label: string) => void
  onClass: (label: string) => void
  onAlias: (label: string, name: string) => void
}) {
  const named = clues.filter((c) => c.class_name !== null)
  const others = clues.filter((c) => c.class_name === null)
  const left = classes.filter((name) => !named.some((c) => c.class_name === name))
  return (
    <section aria-label="Labels say" className="space-y-1 border-b border-stone-300 pb-2 dark:border-stone-700">
      <h2 className={`text-sm ${muted}`}>Labels say:</h2>
      {named.length === 0 && <p className={`text-sm ${muted}`}>nothing of these classes</p>}
      <ul className="space-y-1">
        {named.map((clue) => {
          const name = clue.class_name!
          const state = stateOf(clue, boxes, absent)
          const added = clue.sources.includes(ADDED_HERE)
          return (
            <li
              key={name}
              style={{ borderLeft: `6px solid ${colour(name)}` }}
              className="bg-white px-2 py-1 dark:bg-stone-800"
            >
              <div className="flex items-baseline gap-2">
                <span
                  className={`truncate ${state === 'absent' ? 'line-through' : ''}`}
                  title={`${clue.labels.join(', ')} (${clue.sources.map((s) => s || 'label file').join(', ')})`}
                >
                  {name}
                </span>
                <span
                  className={`ml-auto shrink-0 text-xs ${state === 'missing' ? 'font-semibold text-amber-700 dark:text-amber-400' : muted}`}
                >
                  {SAYS[state]}
                </span>
              </div>
              {state !== 'boxed' && (
                <div className="flex flex-wrap gap-1">
                  {state === 'missing' && (
                    <button className={small} onClick={() => onDraw(name)}>
                      Draw it
                    </button>
                  )}
                  {state === 'suggested' && (
                    <button
                      className={small}
                      onClick={() => onShow(boxes.findIndex((b) => b.class_name === name))}
                    >
                      Show it
                    </button>
                  )}
                  <button className={small} onClick={() => onAbsent(name, state !== 'absent')}>
                    {state === 'absent' ? 'Undo' : 'Not there'}
                  </button>
                  {added && (
                    <button
                      className={small}
                      onClick={() => onForget(name)}
                      title="Take back that you added this label"
                    >
                      Remove label
                    </button>
                  )}
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {left.length > 0 && (
        <select
          aria-label="Add a label: a class that is on the photo"
          className={`${small} w-full bg-white dark:bg-stone-800`}
          value=""
          onChange={(e) => {
            onAdd(e.target.value)
            // Or the keys go to the list.
            e.target.blur()
          }}
        >
          <option value="">+ there is also…</option>
          {left.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
      )}
      {others.length > 0 && (
        <details className="text-sm">
          <summary className={`cursor-pointer ${muted}`}>{others.length} not a class here</summary>
          <ul className="max-h-40 space-y-1 overflow-auto pt-1">
            {others.map(({ labels: [label] }) => (
              <li key={label} className="flex items-center gap-1">
                <span className="min-w-0 grow truncate" title={label}>
                  {nameOf(label!)}
                </span>
                <select
                  aria-label={`What ${label} is`}
                  className={`${small} w-24 bg-white dark:bg-stone-800`}
                  value=""
                  onChange={(e) => {
                    const chosen = e.target.value
                    e.target.blur()
                    if (chosen === 'add') onClass(nameOf(label!))
                    else onAlias(nameOf(label!), chosen.slice(1))
                  }}
                >
                  <option value="">use as…</option>
                  <option value="add">a new class</option>
                  {classes.map((name) => (
                    <option key={name} value={`=${name}`}>
                      same as {name}
                    </option>
                  ))}
                </select>
              </li>
            ))}
          </ul>
        </details>
      )}
      {context.length > 0 && (
        <p className={`text-sm ${muted}`}>
          <span className="font-medium">Context:</span> {context.join(', ')}
        </p>
      )}
    </section>
  )
}
