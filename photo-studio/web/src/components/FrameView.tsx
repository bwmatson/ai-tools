import { useRef } from 'react'
import { readTransfer, type Payload } from '../images.ts'
import type { Action } from '../studio.ts'
import type { Frame, Photo } from 'photo-core'

interface Props {
  frame: Frame
  index: number
  photo: Photo | undefined
  placement: { width: number; left: number; top: number } | null
  tpl: { w: number; h: number }
  pickedPhoto: string | null
  dispatch: (a: Action) => void
  onPickFile: () => void
  onContextMenu: (x: number, y: number) => void
  onDragOver: () => void
  onDragLeave: () => void
  onDrop: (payload: Payload) => void
}

interface Drag {
  sx: number
  sy: number
  px: number
  py: number
  /** Screen pixels per template pixel, when the drag began. */
  k: number
  moved: boolean
}

const pct = (v: number) => `${Math.round(v * 1e4) / 1e2}%`

/** One frame: drag its photo to move it, scroll/keys to zoom; the photo never leaves the frame. */
export function FrameView({
  frame,
  index,
  photo,
  placement,
  tpl,
  pickedPhoto,
  dispatch,
  onPickFile,
  onContextMenu,
  onDragOver,
  onDragLeave,
  onDrop,
}: Props) {
  const drag = useRef<Drag | null>(null)
  const justDragged = useRef(false)
  const label = `Frame ${index + 1}`

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (!photo) return
    const step = frame.w * tpl.w * (e.shiftKey ? 0.1 : 0.02)
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [step, 0],
      ArrowRight: [-step, 0],
      ArrowUp: [0, step],
      ArrowDown: [0, -step],
    }
    const move = moves[e.key]
    if (move) {
      e.preventDefault()
      dispatch({ type: 'pan', frameId: frame.id, dx: move[0], dy: move[1] })
    } else if (e.key === '+' || e.key === '=') {
      e.preventDefault()
      dispatch({ type: 'zoom', frameId: frame.id, zoom: frame.zoom * 1.1 })
    } else if (e.key === '-' || e.key === '_') {
      e.preventDefault()
      dispatch({ type: 'zoom', frameId: frame.id, zoom: frame.zoom / 1.1 })
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault()
      dispatch({ type: 'removePhoto', frameId: frame.id })
    }
  }

  return (
    <button
      type="button"
      data-frame-id={frame.id}
      aria-label={
        photo
          ? `${label}, ${photo.name}. Drag to reposition, scroll to zoom, arrow keys to nudge, plus or minus to zoom.`
          : `${label}, empty. Click to choose a photo, or drop one here.`
      }
      className="absolute z-[2] p-0 border-0 overflow-hidden bg-[#E8E6E0] touch-none focus-visible:outline-[3px] focus-visible:outline-[#2F6FEB] focus-visible:-outline-offset-[3px]"
      style={{
        left: pct(frame.x),
        top: pct(frame.y),
        width: pct(frame.w),
        height: pct(frame.h),
        cursor: photo ? 'grab' : 'pointer',
      }}
      onPointerDown={(e) => {
        if (e.button !== 0) return // right-click opens the menu, it must not start a drag
        justDragged.current = false
        dispatch({ type: 'selectFrame', id: frame.id })
        if (!photo) {
          drag.current = null
          return
        }
        drag.current = {
          sx: e.clientX,
          sy: e.clientY,
          px: frame.px,
          py: frame.py,
          k: e.currentTarget.getBoundingClientRect().width / (frame.w * tpl.w),
          moved: false,
        }
        e.currentTarget.setPointerCapture(e.pointerId)
      }}
      onPointerMove={(e) => {
        const d = drag.current
        if (!d) return
        if (Math.abs(e.clientX - d.sx) + Math.abs(e.clientY - d.sy) > 3) d.moved = true
        dispatch({
          type: 'setPan',
          frameId: frame.id,
          px: d.px + (e.clientX - d.sx) / d.k,
          py: d.py + (e.clientY - d.sy) / d.k,
        })
      }}
      onPointerUp={() => {
        if (drag.current) justDragged.current = drag.current.moved
        drag.current = null
      }}
      onPointerCancel={() => {
        drag.current = null
      }}
      onClick={() => {
        if (justDragged.current) {
          justDragged.current = false
          return
        }
        if (pickedPhoto) dispatch({ type: 'assignPicked', frameId: frame.id })
        else if (!photo) onPickFile()
      }}
      onKeyDown={onKeyDown}
      onContextMenu={(e) => {
        e.preventDefault()
        dispatch({ type: 'selectFrame', id: frame.id })
        onContextMenu(e.clientX, e.clientY)
      }}
      onDragOver={(e) => {
        e.preventDefault()
        e.stopPropagation()
        onDragOver()
      }}
      onDragLeave={onDragLeave}
      onDrop={(e) => {
        e.preventDefault()
        e.stopPropagation()
        const data = e.dataTransfer.getData('text/plain')
        if (data.startsWith('photo:')) {
          onDragLeave()
          dispatch({ type: 'assignById', frameId: frame.id, photoId: data.slice('photo:'.length) })
          return
        }
        const payload = readTransfer(e.dataTransfer)
        if (payload.files.length || payload.url) onDrop(payload)
      }}
    >
      {photo && placement && (
        <img
          src={photo.src}
          alt=""
          draggable={false}
          className="absolute h-auto max-w-none pointer-events-none"
          style={{ left: pct(placement.left / 100), top: pct(placement.top / 100), width: pct(placement.width / 100) }}
        />
      )}
      {!photo && (
        <span className="absolute inset-0 flex flex-col items-center justify-center gap-1.5 text-[#5F5F58] text-[13px] font-medium pointer-events-none">
          Drop or click to add
        </span>
      )}
    </button>
  )
}
