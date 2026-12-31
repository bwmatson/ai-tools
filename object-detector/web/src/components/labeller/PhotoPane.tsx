import type { RefObject } from 'react'
import { api, type ImageRecord, type Project } from '../../api.ts'
import { Canvas, type Controls } from '../Canvas.tsx'
import { Unreadable } from './Notices.tsx'

type CanvasProps = Parameters<typeof Canvas>[0]

interface Props
  extends Omit<CanvasProps, 'image' | 'url' | 'classes' | 'currentClass' | 'controls'> {
  projectId: number
  position: number
  project: Project | undefined
  image: ImageRecord | undefined
  loaded: boolean
  current: number
  controls: RefObject<Controls | undefined>
  onRetry: () => void
  onLabelAgain: () => void
}

// The photo and its boxes, or why they can't be shown.
export function PhotoPane({
  projectId,
  position,
  project,
  image,
  loaded,
  current,
  controls,
  onRetry,
  onLabelAgain,
  ...canvas
}: Props) {
  return (
    <div className="min-w-0 grow bg-stone-800 dark:bg-black">
      {image?.position === position && image.read_error && (
        <Unreadable error={image.read_error} onRetry={onRetry} onLabelAgain={onLabelAgain} />
      )}
      {project && image && loaded && (
        <Canvas
          key={position}
          image={image}
          url={api.imageUrl(projectId, image.position)}
          classes={project.classes}
          currentClass={project.classes[current]}
          controls={(c) => (controls.current = c)}
          {...canvas}
        />
      )}
    </div>
  )
}
