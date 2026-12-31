import type { Dispatch, RefObject, SetStateAction } from 'react'
import type { Clue, Finding, Project } from '../../api.ts'
import type { Box } from '../../boxes.ts'
import type { Controls, Selected } from '../Canvas.tsx'
import { Clues } from '../Clues.tsx'
import type { Actions } from './actions.ts'
import { BoxList } from './BoxList.tsx'

interface Props {
  project: Project | undefined
  loaded: boolean
  done: boolean
  boxes: Box[]
  clues: Clue[]
  context: string[]
  absent: string[]
  known: Box[]
  findings: Finding[]
  selected: Selected | undefined
  editing: number | undefined
  setEditing: Dispatch<SetStateAction<number | undefined>>
  colour: (name: string | undefined) => `#${string}`
  setCurrent: Dispatch<SetStateAction<number>>
  controls: RefObject<Controls | undefined>
  actions: Actions
}

// Beside the photo: what its labels say, and its boxes.
export function SidePanel({
  project,
  loaded,
  done,
  boxes,
  clues,
  context,
  absent,
  known,
  findings,
  selected,
  editing,
  setEditing,
  colour,
  setCurrent,
  controls,
  actions,
}: Props) {
  return (
    <div className="w-64 space-y-2 overflow-auto">
      {project && loaded && (
        <Clues
          clues={clues}
          context={context}
          boxes={boxes}
          absent={absent}
          classes={project.classes}
          colour={colour}
          onDraw={(name) => {
            controls.current?.deselect()
            setCurrent(project.classes.indexOf(name))
          }}
          onShow={(index) => actions.show(index)}
          onAbsent={actions.setAbsent}
          onAdd={actions.addClue}
          onForget={actions.forget}
          onClass={actions.addClass}
          onAlias={actions.alias}
        />
      )}
      <BoxList
        boxes={boxes}
        findings={findings}
        empty={loaded && done && boxes.length === 0}
        known={known}
        classes={project?.classes}
        colour={colour}
        selected={selected?.index}
        editing={editing}
        setEditing={setEditing}
        onLook={(finding) => controls.current?.look(finding)}
        actions={actions}
      />
    </div>
  )
}
