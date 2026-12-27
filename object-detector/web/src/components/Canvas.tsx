import { useEffect, useMemo, useRef } from 'react'
import {
  Annotorious,
  OpenSeadragonAnnotator,
  OpenSeadragonViewer,
  useAnnotator,
  useSelection,
  type AnnotoriousOpenSeadragonAnnotator as Annotator,
} from '@annotorious/react'
import '@annotorious/react/annotorious-react.css'
import OpenSeadragon from 'openseadragon'
import { classOf, hit, tag, toAnnotation, toBoxes, type Box, type Rectangle } from '../boxes.ts'
import type { ImageRecord } from '../api.ts'

export interface Selected {
  id: string
  className?: string
}

export interface Controls {
  setClass(id: string, className: string): void
  remove(id: string): void
}

interface Props {
  image: ImageRecord
  url: string
  drawing: boolean
  currentClass: string
  colour: (className: string | undefined) => `#${string}`
  onChange: (boxes: Box[]) => void
  onSelect: (selected: Selected | undefined) => void
  controls: (controls: Controls | undefined) => void
}

// Keeps Annotorious and the page in step: loads the saved boxes, gives a new one
// the current class, and reports every change.
function Sync({ image, currentClass, onChange, onSelect, controls }: Omit<Props, 'url' | 'drawing' | 'colour'>) {
  const annotator = useAnnotator<Annotator>()
  const { selected } = useSelection()
  const latest = useRef({ currentClass, onChange })
  useEffect(() => {
    latest.current = { currentClass, onChange }
  })

  useEffect(() => {
    if (!annotator) return
    const all = () => annotator.getAnnotations() as unknown as Rectangle[]
    const report = () => latest.current.onChange(toBoxes(all(), image, latest.current.currentClass))
    annotator.setAnnotations(
      image.boxes.map((box) => toAnnotation(box, crypto.randomUUID())) as never,
      true,
    )
    const changed = () => {
      // A box just drawn has no class yet.
      const untagged = all().find((a) => !classOf(a))
      if (untagged)
        annotator.updateAnnotation({
          ...untagged,
          bodies: [tag(untagged.id, latest.current.currentClass)],
        } as never)
      report()
    }
    annotator.state.store.observe(changed)
    // While drawing is on, Annotorious doesn't select on a click, so do it here.
    const element = annotator.viewer.element
    let pressed: { x: number; y: number } | undefined
    const press = (e: PointerEvent) => {
      pressed = { x: e.clientX, y: e.clientY }
    }
    const release = (e: PointerEvent) => {
      const from = pressed
      pressed = undefined
      if (!from || e.button !== 0 || Math.hypot(e.clientX - from.x, e.clientY - from.y) >= 5) return
      const frame = element.getBoundingClientRect()
      const point = annotator.viewer.viewport.viewerElementToImageCoordinates(
        new OpenSeadragon.Point(e.clientX - frame.left, e.clientY - frame.top),
      )
      // After Annotorious has had its own turn at the event.
      window.setTimeout(() => {
        const found = hit(all(), point.x, point.y)
        annotator.setSelected(found?.id)
      })
    }
    element.addEventListener('pointerdown', press, true)
    element.addEventListener('pointerup', release, true)
    controls({
      setClass(id, className) {
        const found = all().find((a) => a.id === id)
        if (!found) return
        annotator.updateAnnotation({ ...found, bodies: [tag(id, className)] } as never)
        report()
      },
      remove(id) {
        annotator.removeAnnotation(id)
        report()
      },
    })
    return () => {
      annotator.state.store.unobserve(changed)
      element.removeEventListener('pointerdown', press, true)
      element.removeEventListener('pointerup', release, true)
      controls(undefined)
    }
    // The boxes are read once: later changes come from the annotator itself.
  }, [annotator, image.position])

  const chosen = selected[0]?.annotation as unknown as Rectangle | undefined
  const id = chosen?.id
  const className = chosen && classOf(chosen)
  useEffect(() => {
    onSelect(id ? { id, className } : undefined)
  }, [id, className, onSelect])
  return null
}

export function Canvas({ image, url, drawing, colour, ...sync }: Props) {
  const options = useMemo(
    () => ({
      prefixUrl: '',
      tileSources: { type: 'image', url, buildPyramid: false },
      showNavigationControl: false,
      // A click would zoom; only the wheel and pinch do.
      gestureSettingsMouse: { clickToZoom: false, dblClickToZoom: false },
      maxZoomPixelRatio: 8,
    }),
    [url],
  )
  return (
    <Annotorious>
      <OpenSeadragonAnnotator
        autoSave
        tool="rectangle"
        drawingMode="drag"
        drawingEnabled={drawing}
        style={(annotation: unknown) => {
          const stroke = colour(classOf(annotation as Rectangle))
          return { stroke, fill: stroke, strokeWidth: 2, fillOpacity: 0.08 }
        }}
      >
        <OpenSeadragonViewer className="h-full w-full" options={options} />
        <Sync image={image} {...sync} />
      </OpenSeadragonAnnotator>
    </Annotorious>
  )
}
