import { useCallback, useRef, useState } from 'react'
import { api, type Finding, type ImageRecord, type Project } from '../api.ts'
import { active, useJobs } from '../jobs.ts'
import { Modes } from './Modes.tsx'
import { colourOf } from '../colours.ts'
import type { Box } from '../boxes.ts'
import type { Controls, Selected } from './Canvas.tsx'
import { actionsFor } from './labeller/actions.ts'
import { ClassBar, Hint, Toolbar } from './labeller/Controls.tsx'
import { Header } from './labeller/Header.tsx'
import { MissingWarning, Suggestions } from './labeller/Notices.tsx'
import { PhotoPane } from './labeller/PhotoPane.tsx'
import { shortcuts } from './labeller/shortcuts.ts'
import { SidePanel } from './labeller/SidePanel.tsx'
import { useAutosave, type Filing } from './labeller/useAutosave.ts'
import { standing, useDraftGuard, useFiles } from './labeller/useDrafts.ts'
import { useHeard, usePhotoLoad, useProjectAround, useReload } from './labeller/useLoading.ts'
import { useShortcuts } from './labeller/useShortcuts.ts'

export function Labeller({ projectId, position }: { projectId: number; position: number }) {
  const [project, setProject] = useState<Project>()
  const [image, setImage] = useState<ImageRecord>()
  const [boxes, setBoxes] = useState<Box[]>([])
  const [done, setDone] = useState(false)
  const [selected, setSelected] = useState<Selected>()
  const [current, setCurrent] = useState(0)
  // While Space is held, dragging moves the photo instead of drawing.
  const [panning, setPanning] = useState(false)
  // The same, switched on until switched off.
  const [hand, setHand] = useState(false)
  const [enhanced, setEnhanced] = useState(false)
  const [status, setStatus] = useState('')
  // Tighten each box as it is drawn; remembered.
  const [auto, setAuto] = useState(() => localStorage.getItem('auto-tighten') === 'true')
  const controls = useRef<Controls>(undefined)
  // The photo's boxes as the server has them, for their scores.
  const [known, setKnown] = useState<Box[]>([])
  // What the champion is sure of that isn't labelled.
  const [findings, setFindings] = useState<Finding[]>([])
  const { jobs, worker, refresh } = useJobs(projectId)
  const job = jobs.find(active) ?? jobs[0]
  const suggesting = jobs.some((j) => j.kind === 'suggest' && !j.params.trial && active(j))
  const { reload, readAgain } = useReload(suggesting)
  // The listed box whose class is being changed.
  const [editing, setEditing] = useState<number>()
  const [filing, setFiling] = useState<Filing>()
  const { clues, absent, context, heard } = useHeard()
  // Confirm was pressed with labels that have no box: pressing it again goes on.
  const [warned, setWarned] = useState(false)
  const { saved, shown, flush, boxesChanged, confirmBoxes } = useAutosave({
    projectId,
    position,
    heard,
    setBoxes,
    setDone,
    setWarned,
    setStatus,
    setFindings,
    setFiling,
    setProject,
  })

  const fail = (e: Error) => setStatus(e.message)

  const { around, setAround } = useProjectAround(projectId, position, setProject, fail)
  usePhotoLoad({
    projectId,
    position,
    reload,
    flush,
    heard,
    fail,
    saved,
    setImage,
    setSelected,
    setEditing,
    setStatus,
    setWarned,
    setBoxes,
    setKnown,
    setFindings,
    setDone,
    setFiling,
  })
  const { loaded, notYet, draft, missing } = standing({ image, position, boxes, done, filing, clues, absent })
  useDraftGuard({ draft, notYet, boxes, clues, absent, confirmBoxes })
  // The worker writes the files a moment later.
  const files = useFiles({ project, filing, loaded, projectId, position, setFiling })

  const pick = useCallback(
    (index: number) => {
      const name = project?.classes[index]
      if (!name) return
      setCurrent(index)
      if (selected) controls.current?.setClass(selected.id, name)
    },
    [project, selected],
  )

  const erase = useCallback(() => {
    if (selected) controls.current?.remove(selected.id)
  }, [selected])

  const tighten = useCallback(
    (id: string) => {
      const drawn = controls.current?.boxOf(id)
      if (!drawn) return
      setStatus('Tightening…')
      api.tighten(projectId, position, drawn).then(
        (found) => {
          // Not if it has been moved, removed or left behind in the meantime.
          const now = controls.current?.boxOf(id)
          if (JSON.stringify(now) !== JSON.stringify(drawn)) return
          const { x, y, width, height } = found
          controls.current?.replace(id, { ...drawn, x, y, width, height })
        },
        (e: Error) => setStatus(`Not tightened: ${e.message}`),
      )
    },
    [projectId, position],
  )

  const actions = actionsFor({
    projectId,
    position,
    project,
    around,
    boxes,
    clues,
    absent,
    missing,
    warned,
    hand,
    controls,
    shown,
    flush,
    confirmBoxes,
    heard,
    fail,
    refreshJobs: refresh,
    readAgain,
    setProject,
    setAround,
    setStatus,
    setWarned,
    setKnown,
    setFindings,
  })
  const { go, finish } = actions

  useShortcuts(
    shortcuts({
      around,
      selected,
      boxes,
      done,
      loaded,
      warned,
      notYet,
      controls,
      erase,
      go,
      tighten,
      pick,
      finish,
      setPanning,
      setHand,
      setEnhanced,
      setStatus,
    }),
    () => setPanning(false),
  )

  const colour = useCallback(
    (name: string | undefined) => colourOf(project?.classes ?? [], name),
    [project],
  )

  const suggested = boxes.filter((b) => b.suggested).length

  return (
    <div className="flex h-full flex-col gap-2 p-3">
      <Header
        projectId={projectId}
        project={project}
        around={around}
        image={image}
        job={job}
        worker={worker}
        suggesting={suggesting}
        onSuggest={actions.suggest}
        draft={draft}
        done={done}
        files={files}
        status={status}
      />
      {project && <Modes project={project} onMode={actions.enter} onRefresh={actions.refreshFolder} />}
      {/* Classes and controls share a line when both fit; if not, the controls
          move to their own, together. */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ClassBar project={project} current={current} colour={colour} onPick={pick} onAdd={() => actions.addClass()} />
        <Toolbar
          selected={selected}
          auto={auto}
          onAuto={setAuto}
          onTighten={tighten}
          onErase={erase}
          loaded={loaded}
          boxes={boxes}
          done={done}
          notYet={notYet}
          warned={warned}
          missing={missing}
          onFinish={finish}
          around={around}
          project={project}
          onGo={go}
          onNextUnsure={actions.nextUnsure}
          onNextUnlabelled={actions.nextUnlabelled}
        />
      </div>
      <Hint selected={selected} />
      {suggested > 0 && <Suggestions count={suggested} controls={controls} />}
      {warned && missing.length > 0 && <MissingWarning missing={missing} />}
      <div className="flex min-h-0 grow gap-2">
        <PhotoPane
          projectId={projectId}
          position={position}
          project={project}
          image={image}
          loaded={loaded}
          onRetry={readAgain}
          onLabelAgain={actions.labelAgain}
          drawing={!panning && !hand}
          hand={hand}
          onHand={() => setHand((on) => !on)}
          enhanced={enhanced}
          onEnhance={() => setEnhanced((on) => !on)}
          known={known}
          findings={findings}
          current={current}
          colour={colour}
          onChange={boxesChanged}
          onSelect={setSelected}
          onDrawn={(id) => auto && tighten(id)}
          controls={controls}
        />
        <SidePanel
          project={project}
          loaded={loaded}
          done={done}
          boxes={boxes}
          clues={clues}
          context={context}
          absent={absent}
          known={known}
          findings={findings}
          selected={selected}
          editing={editing}
          setEditing={setEditing}
          colour={colour}
          setCurrent={setCurrent}
          controls={controls}
          actions={actions}
        />
      </div>
    </div>
  )
}
