import { useAnnotator, type AnnotoriousOpenSeadragonAnnotator as Annotator } from '@annotorious/react'
import OpenSeadragon from 'openseadragon'
import { useEffect } from 'react'

const ZOOM = 1.4
// How much of what is in view one arrow moves by.
const STEP = 0.2

interface Props {
  // Dragging moves the photo instead of drawing.
  hand: boolean
  onHand: () => void
  // Brighter and sharper on screen only; the file is not touched.
  enhanced: boolean
  onEnhance: () => void
}

// The sharpening is an SVG filter: CSS has none of its own.
const ENHANCE = 'url(#sharpen) brightness(1.45) contrast(1.05)'

// Zoom, pan and reset over the photo, laid out as on a Mermaid diagram.
export function ViewPad({ hand, onHand, enhanced, onEnhance }: Props) {
  const annotator = useAnnotator<Annotator>()

  useEffect(() => {
    // The photo's own canvas, so that boxes keep their colours.
    const canvas = annotator?.viewer.drawer.canvas as HTMLElement | undefined
    if (canvas) canvas.style.filter = enhanced ? ENHANCE : ''
  }, [annotator, enhanced])
  const view = () => annotator?.viewer.viewport

  const zoom = (by: number) => {
    view()?.zoomBy(by)
    view()?.applyConstraints()
  }
  const pan = (x: number, y: number) => {
    const viewport = view()
    if (!viewport) return
    const { width, height } = viewport.getBounds()
    viewport.panBy(new OpenSeadragon.Point(x * width * STEP, y * height * STEP))
    viewport.applyConstraints()
  }

  const button = (label: string, icon: string, place: string, act: () => void) => (
    <button
      aria-label={label}
      title={label}
      className={`${place} h-8 w-8 rounded border border-stone-300 bg-white/90 hover:bg-stone-100 dark:border-stone-600 dark:bg-stone-800/90 dark:hover:bg-stone-700`}
      onClick={(e) => {
        act()
        // Or Space, which moves the photo, presses the button again.
        e.currentTarget.blur()
      }}
    >
      {icon}
    </button>
  )

  return (
    <div className="absolute right-2 bottom-2 grid grid-cols-3 gap-1">
      <svg className="absolute h-0 w-0" aria-hidden="true">
        <filter id="sharpen" colorInterpolationFilters="sRGB">
          <feConvolveMatrix order="3" preserveAlpha="true" kernelMatrix="0 -0.4 0 -0.4 2.6 -0.4 0 -0.4 0" />
        </filter>
      </svg>
      <button
        aria-label="Enhance"
        aria-pressed={enhanced}
        title="Brighten and sharpen on screen (e)"
        className={`col-start-1 row-start-3 h-8 w-8 rounded border ${enhanced ? 'border-stone-800 bg-stone-800 text-white dark:border-stone-100 dark:bg-stone-100 dark:text-stone-900' : 'border-stone-300 bg-white/90 hover:bg-stone-100 dark:border-stone-600 dark:bg-stone-800/90 dark:hover:bg-stone-700'}`}
        onClick={(e) => {
          onEnhance()
          e.currentTarget.blur()
        }}
      >
        ✨
      </button>
      <button
        aria-label="Drag to move"
        aria-pressed={hand}
        title="Drag to move the photo (m)"
        className={`col-start-1 row-start-1 h-8 w-8 rounded border ${hand ? 'border-stone-800 bg-stone-800 dark:border-stone-100 dark:bg-stone-100' : 'border-stone-300 bg-white/90 hover:bg-stone-100 dark:border-stone-600 dark:bg-stone-800/90 dark:hover:bg-stone-700'}`}
        onClick={(e) => {
          onHand()
          e.currentTarget.blur()
        }}
      >
        ✋
      </button>
      {button('Move up', '↑', 'col-start-2 row-start-1', () => pan(0, -1))}
      {button('Zoom in', '+', 'col-start-3 row-start-1', () => zoom(ZOOM))}
      {button('Move left', '←', 'col-start-1 row-start-2', () => pan(-1, 0))}
      {button('Reset view', '⟲', 'col-start-2 row-start-2', () => view()?.goHome())}
      {button('Move right', '→', 'col-start-3 row-start-2', () => pan(1, 0))}
      {button('Move down', '↓', 'col-start-2 row-start-3', () => pan(0, 1))}
      {button('Zoom out', '−', 'col-start-3 row-start-3', () => zoom(1 / ZOOM))}
    </div>
  )
}
