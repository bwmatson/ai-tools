import type { Dispatch, SetStateAction } from 'react'
import type { Finding } from '../../api.ts'
import { REVIEW_BELOW, sameAs, type Box } from '../../boxes.ts'
import { icon, muted } from '../../styles.ts'
import type { Actions } from './actions.ts'

type Colour = (name: string | undefined) => string

// What the server knows of a box: its score, whether that calls for a second
// look, and whether only the photo's labels got it suggested.
function scored(box: Box, known: Box[]) {
  const about = sameAs(box, known)
  const score = about?.score
  return {
    score,
    unsure: !box.suggested && score != null && score < REVIEW_BELOW && !about?.reviewed,
    fromLabel: box.suggested && about?.from_label,
  }
}

type Scored = ReturnType<typeof scored>

function BoxName({ box, score, unsure, fromLabel }: { box: Box } & Scored) {
  return (
    <>
      {box.class_name}
      {box.suggested && '?'}{' '}
      <span className="text-xs text-stone-500 dark:text-stone-400">
        {box.width}×{box.height}
      </span>
      {score != null && (
        <span
          className={`ml-1 text-xs ${unsure ? 'font-semibold text-red-700 dark:text-red-400' : muted}`}
          title="The model's confidence in this box"
        >
          {Math.round(score * 100)}%
        </span>
      )}
      {fromLabel && (
        <span
          className="ml-1 text-xs text-amber-700 dark:text-amber-400"
          title="Less sure than usual: suggested because the photo's labels name it"
        >
          from label
        </span>
      )}
    </>
  )
}

interface RowProps {
  box: Box
  index: number
  known: Box[]
  selected: boolean
  editing: boolean
  classes: string[] | undefined
  colour: Colour
  setEditing: Dispatch<SetStateAction<number | undefined>>
  actions: Pick<Actions, 'withBox' | 'show' | 'confirm'>
}

function BoxRow({ box, index: i, known, selected, editing, classes, colour, setEditing, actions }: RowProps) {
  const { withBox, show, confirm } = actions
  const about = scored(box, known)
  return (
    <li
      style={{
        borderLeft: `6px ${box.suggested ? 'dashed' : 'solid'} ${colour(box.class_name)}`,
      }}
      className={`flex items-center gap-1 bg-white px-2 dark:bg-stone-800 ${selected ? 'ring-2 ring-inset ring-stone-800 dark:ring-stone-100' : ''}`}
    >
      {editing ? (
        <select
          autoFocus
          aria-label="Class of this box"
          className="min-w-0 grow rounded border border-stone-300 bg-white dark:border-stone-600 dark:bg-stone-800"
          value={box.class_name}
          onChange={(e) => {
            const name = e.target.value
            withBox(i, (c, id) => c.setClass(id, name))
            setEditing(undefined)
          }}
          onBlur={() => setEditing(undefined)}
          onKeyDown={(e) => e.key === 'Escape' && setEditing(undefined)}
        >
          {classes?.map((name) => <option key={name}>{name}</option>)}
        </select>
      ) : (
        <button
          className="min-w-0 grow truncate py-1 text-left"
          aria-pressed={selected}
          onClick={() => show(i)}
        >
          <BoxName box={box} {...about} />
        </button>
      )}
      {box.suggested && (
        <button
          className={icon}
          title="Accept suggestion"
          aria-label={`Accept box ${i + 1}`}
          onClick={() => withBox(i, (c, id) => c.accept([id]))}
        >
          ✓
        </button>
      )}
      {about.unsure && (
        <button
          className={icon}
          title="Looks right"
          aria-label={`Box ${i + 1} looks right`}
          onClick={() => confirm(box)}
        >
          ✓
        </button>
      )}
      <button
        className={icon}
        title="Change class"
        aria-label={`Change the class of box ${i + 1}`}
        onClick={() => {
          show(i)
          setEditing(i)
        }}
      >
        ✎
      </button>
      <button
        className={icon}
        title="Delete box"
        aria-label={`Delete box ${i + 1}`}
        onClick={() => {
          setEditing(undefined)
          withBox(i, (c, id) => c.remove(id))
        }}
      >
        🗑
      </button>
    </li>
  )
}

function FindingRow({
  finding,
  colour,
  onLook,
  onAgree,
  onDismiss,
}: {
  finding: Finding
  colour: Colour
  onLook: (finding: Finding) => void
  onAgree: (finding: Finding) => void
  onDismiss: (finding: Finding) => void
}) {
  const missing = finding.kind === 'missing'
  const change = `Change the box to ${finding.class_name}`
  return (
    <li
      style={{ borderLeft: `6px dotted ${colour(finding.class_name)}` }}
      className="flex items-center gap-1 bg-white px-2 dark:bg-stone-800"
    >
      <button
        className="min-w-0 grow truncate py-1 text-left"
        onClick={() => onLook(finding)}
      >
        {missing ? 'no box: ' : 'rather: '}
        {finding.class_name}{' '}
        <span className="text-xs text-stone-500 dark:text-stone-400">
          {Math.round(finding.score * 100)}%
        </span>
      </button>
      <button
        className={icon}
        title={missing ? 'Add this box' : change}
        aria-label={missing ? `Add a box for the ${finding.class_name}` : change}
        onClick={() => onAgree(finding)}
      >
        ✓
      </button>
      <button
        className={icon}
        title="Dismiss: the labels are right"
        aria-label={`Dismiss the ${finding.class_name}`}
        onClick={() => onDismiss(finding)}
      >
        ✕
      </button>
    </li>
  )
}

// The boxes on the photo, and where the model disagrees with them.
export function BoxList({
  boxes,
  findings,
  empty,
  selected,
  editing,
  onLook,
  actions,
  ...row
}: Pick<RowProps, 'known' | 'classes' | 'colour' | 'setEditing'> & {
  boxes: Box[]
  findings: Finding[]
  // Confirmed as having nothing on it.
  empty: boolean
  selected: number | undefined
  editing: number | undefined
  onLook: (finding: Finding) => void
  actions: Pick<Actions, 'withBox' | 'show' | 'confirm' | 'agree' | 'dismiss'>
}) {
  return (
    <ul className="space-y-1">
      {boxes.map((box, i) => (
        <BoxRow key={i} box={box} index={i} selected={selected === i} editing={editing === i} actions={actions} {...row} />
      ))}
      {findings.length > 0 && (
        <li className="pt-2 text-sm text-stone-500 dark:text-stone-400">
          A model disagrees (dotted):
        </li>
      )}
      {findings.map((finding) => (
        <FindingRow
          key={finding.id}
          finding={finding}
          colour={row.colour}
          onLook={onLook}
          onAgree={actions.agree}
          onDismiss={actions.dismiss}
        />
      ))}
      {empty && <li className="text-stone-500 dark:text-stone-400">No objects</li>}
    </ul>
  )
}
