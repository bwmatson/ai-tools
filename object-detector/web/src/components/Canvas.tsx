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
import {
  accepted,
  classOf,
  hit,
  isSuggested,
  sameAs,
  tag,
  toAnnotation,
  toBoxes,
  withClass,
  type Box,
  type Rectangle,
} from '../boxes.ts'
import type { Finding, ImageRecord } from '../api.ts'
import { BoxBar } from './BoxBar.tsx'
import { ViewPad } from './ViewPad.tsx'

export interface Selected {
  id: string
  className?: string
  // Its place in the list of boxes.
  index: number
}

export interface Controls {
  // The box at this place in the list of boxes.
  idAt(index: number): string | undefined
  select(id: string): void
  // Brings the box to the middle of the view, at the same zoom.
  centre(id: string): void
  deselect(): void
  setClass(id: string, className: string): void
  // Makes these suggestions the person's own.
  accept(ids: string[]): void
  // Every box still only suggested.
  suggestions(): string[]
  // The box as it is now, if it is still there.
  boxOf(id: string): Box | undefined
  replace(id: string, box: Box): void
  add(box: Box): void
  // Brings a place on the photo to the middle of the view, at the same zoom.
  look(place: { x: number; y: number; width: number; height: number }): void
  remove(id: string): void
}

interface Props {
  image: ImageRecord
  url: string
  drawing: boolean
  hand: boolean
  onHand: () => void
  enhanced: boolean
  onEnhance: () => void
  classes: string[]
  // The boxes as the server has them, for their scores.
  known: Box[]
  // What the champion would add or change, outlined.
  findings: Finding[]
  currentClass: string
  colour: (className: string | undefined) => `#${string}`
  onChange: (boxes: Box[]) => void
  onSelect: (selected: Selected | undefined) => void
  // A person has just drawn this box.
  onDrawn: (id: string) => void
  controls: (controls: Controls | undefined) => void
}

// Keeps Annotorious and the page in step: loads the saved boxes, gives a new one
// the current class, and reports every change.
function Sync({
  image,
  findings,
  currentClass,
  colour,
  onChange,
  onSelect,
  onDrawn,
  controls,
  scoreOf,
}: Omit<Props, 'url' | 'drawing' | 'hand' | 'onHand' | 'enhanced' | 'onEnhance' | 'classes' | 'known'> & {
  scoreOf: (annotation: Rectangle) => string
}) {
  const annotator = useAnnotator<Annotator>()
  const { selected } = useSelection()
  const latest = useRef({ currentClass, colour, onChange, onDrawn, scoreOf })
  useEffect(() => {
    latest.current = { currentClass, colour, onChange, onDrawn, scoreOf }
  })

  useEffect(() => {
    if (!annotator) return
    const all = () => annotator.getAnnotations() as unknown as Rectangle[]
    // Those that are listed and saved, in that order.
    const listed = () => all().filter((a) => toBoxes([a], image, '').length > 0)
    const report = () => latest.current.onChange(toBoxes(all(), image, latest.current.currentClass))
    annotator.setAnnotations(
      image.boxes.map((box) => toAnnotation(box, crypto.randomUUID())) as never,
      true,
    )
    const changed = () => {
      // A box just drawn has no class yet.
      const untagged = all().find((a) => !classOf(a))
      if (untagged) {
        annotator.updateAnnotation({
          ...untagged,
          bodies: [tag(untagged.id, latest.current.currentClass)],
        } as never)
        // Annotorious selects a new box, and draws no other while one is
        // selected. After it has done so, let go of it.
        window.setTimeout(() => {
          annotator.setSelected(undefined)
          latest.current.onDrawn(untagged.id)
        })
      }
      report()
      outline()
    }
    // The library can't draw dashes, so each suggestion gets an overlay that can.
    const viewer = annotator.viewer
    let outlines: HTMLElement[] = []
    const outline = () => {
      outlines.forEach((element) => viewer.removeOverlay(element))
      outlines = []
      if (!viewer.world.getItemCount()) return
      for (const annotation of all().filter(isSuggested)) {
        const { x, y, w, h } = annotation.target.selector.geometry
        const element = document.createElement('div')
        element.className = 'suggestion'
        element.style.borderColor = latest.current.colour(classOf(annotation))
        element.dataset.label = `${classOf(annotation)}?${latest.current.scoreOf(annotation)}`
        viewer.addOverlay(element, viewer.viewport.imageToViewportRectangle(x, y, w, h))
        outlines.push(element)
      }
    }
    viewer.addHandler('open', outline)
    outline()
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
      idAt: (index) => listed()[index]?.id,
      select(id) {
        annotator.setSelected(id)
      },
      centre(id) {
        const found = all().find((a) => a.id === id)
        if (!found) return
        const { x, y, w, h } = found.target.selector.geometry
        viewer.viewport.panTo(viewer.viewport.imageToViewportCoordinates(x + w / 2, y + h / 2))
      },
      deselect() {
        annotator.setSelected(undefined)
      },
      boxOf(id) {
        const found = all().find((a) => a.id === id)
        return found && toBoxes([found], image, latest.current.currentClass)[0]
      },
      replace(id, box) {
        annotator.updateAnnotation(toAnnotation(box, id) as never)
        report()
      },
      add(box) {
        annotator.addAnnotation(toAnnotation(box, crypto.randomUUID()) as never)
        report()
      },
      look({ x, y, width, height }) {
        viewer.viewport.panTo(
          viewer.viewport.imageToViewportCoordinates(x + width / 2, y + height / 2),
        )
      },
      setClass(id, className) {
        const found = all().find((a) => a.id === id)
        if (!found) return
        annotator.updateAnnotation(withClass(found, className) as never)
        report()
      },
      accept(ids) {
        for (const found of all().filter((a) => ids.includes(a.id)))
          annotator.updateAnnotation(accepted(found) as never)
        report()
      },
      suggestions: () => all().filter(isSuggested).map((a) => a.id),
      remove(id) {
        // It stays selected otherwise, and the rows below it move up.
        annotator.setSelected(undefined)
        annotator.removeAnnotation(id)
        report()
      },
    })
    return () => {
      annotator.state.store.unobserve(changed)
      viewer.removeHandler('open', outline)
      outlines.forEach((element) => viewer.removeOverlay(element))
      element.removeEventListener('pointerdown', press, true)
      element.removeEventListener('pointerup', release, true)
      controls(undefined)
    }
    // The boxes are read once: later changes come from the annotator itself.
  }, [annotator, image.position])

  useEffect(() => {
    if (!annotator) return
    const viewer = annotator.viewer
    let outlines: HTMLElement[] = []
    const clear = () => {
      outlines.forEach((element) => viewer.removeOverlay(element))
      outlines = []
    }
    const draw = () => {
      clear()
      if (!viewer.world.getItemCount()) return
      for (const { class_name, score, x, y, width, height } of findings) {
        const element = document.createElement('div')
        element.className = 'suggestion finding'
        element.style.borderColor = latest.current.colour(class_name)
        element.dataset.label = `${class_name}? ${Math.round(score * 100)}%`
        viewer.addOverlay(element, viewer.viewport.imageToViewportRectangle(x, y, width, height))
        outlines.push(element)
      }
    }
    viewer.addHandler('open', draw)
    draw()
    return () => {
      viewer.removeHandler('open', draw)
      clear()
    }
  }, [annotator, findings])

  const chosen = selected[0]?.annotation as unknown as Rectangle | undefined
  const id = chosen?.id
  const className = chosen && classOf(chosen)
  useEffect(() => {
    if (!id || !annotator) return onSelect(undefined)
    const all = annotator.getAnnotations() as unknown as Rectangle[]
    const index = all.filter((a) => toBoxes([a], image, '').length > 0).findIndex((a) => a.id === id)
    onSelect({ id, className, index })
  }, [id, className, onSelect, annotator, image])
  return null
}

export function Canvas({ image, url, drawing, hand, onHand, enhanced, onEnhance, classes, known, colour, ...sync }: Props) {
  const own = useRef<Controls>(undefined)
  // " 42%", or nothing for a box no model has scored as it is now.
  const scoreOf = (annotation: Rectangle) => {
    const [box] = toBoxes([annotation], image, '')
    const score = box && sameAs(box, known)?.score
    return score == null ? '' : ` ${Math.round(score * 100)}%`
  }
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
      <div
        className={`relative h-full w-full ${hand ? '[&_.openseadragon-canvas]:cursor-grab [&_.openseadragon-canvas:active]:cursor-grabbing' : ''}`}
      >
        <OpenSeadragonAnnotator
          autoSave
          tool="rectangle"
          drawingMode="drag"
          drawingEnabled={drawing}
          style={(annotation: unknown) => {
            const stroke = colour(classOf(annotation as Rectangle))
            // A suggestion's edge is the dashed overlay's to draw.
            return isSuggested(annotation as Rectangle)
              ? { stroke, fill: stroke, strokeOpacity: 0, strokeWidth: 2, fillOpacity: 0.04 }
              : { stroke, fill: stroke, strokeWidth: 2, fillOpacity: 0.08 }
          }}
        >
          <OpenSeadragonViewer className="h-full w-full" options={options} />
          <Sync
            image={image}
            colour={colour}
            {...sync}
            scoreOf={scoreOf}
            controls={(c) => {
              own.current = c
              sync.controls(c)
            }}
          />
        </OpenSeadragonAnnotator>
        <BoxBar classes={classes} controls={own} scoreOf={scoreOf} />
        <ViewPad hand={hand} onHand={onHand} enhanced={enhanced} onEnhance={onEnhance} />
      </div>
    </Annotorious>
  )
}
