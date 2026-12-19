import { useEffect, useRef, useState } from 'react'
import { placementCss } from 'photo-core'
import { readTransfer, type Payload } from '../images.ts'
import type { Action, Studio } from '../studio.ts'
import type { Rect } from 'photo-core'
import { FrameView } from './FrameView.tsx'

interface Props {
  studio: Studio
  dispatch: (a: Action) => void
  onPickFileFor: (frameId: string) => void
  onContextMenu: (frameId: string, x: number, y: number) => void
  /** Images dropped on the stage or a frame; placed into `frameId` when given. */
  onDrop: (payload: Payload, frameId?: string) => void
}

interface Draft {
  x0: number
  y0: number
  x1: number
  y1: number
}

const MIN_DRAWN = 0.02

export function Stage({ studio, dispatch, onPickFileFor, onContextMenu, onDrop }: Props) {
  const { template, frames, photos, selFrame, templateOnTop, drawing } = studio
  const stageRef = useRef<HTMLDivElement>(null)
  const [dragOver, setDragOver] = useState<string | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const drawBox = useRef<DOMRect | null>(null)
  // Latest state for the native wheel listener, which is attached once.
  const latest = useRef(studio)
  useEffect(() => {
    latest.current = studio
  })

  const W = template?.w ?? 1200
  const H = template?.h ?? 800

  // Wheel zoom needs a non-passive listener to stop the page scrolling.
  useEffect(() => {
    const el = stageRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      const frameEl = (e.target as Element | null)?.closest<HTMLElement>('[data-frame-id]')
      if (!frameEl) return
      const s = latest.current
      const frame = s.frames.find((f) => f.id === frameEl.dataset.frameId)
      if (!frame?.photoId || !s.template) return
      e.preventDefault()
      const rect = frameEl.getBoundingClientRect()
      const k = rect.width / (frame.w * s.template.w)
      if (s.selFrame !== frame.id) dispatch({ type: 'selectFrame', id: frame.id })
      dispatch({
        type: 'zoom',
        frameId: frame.id,
        zoom: frame.zoom * Math.exp(-e.deltaY * 0.0015),
        cx: (e.clientX - rect.left) / k,
        cy: (e.clientY - rect.top) / k,
      })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [dispatch])

  const rel = (e: React.PointerEvent) => {
    const r = drawBox.current!
    return {
      x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
      y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)),
    }
  }
  const finishDraw = () => {
    drawBox.current = null
    if (!draft) return
    const rect: Rect = {
      x: Math.min(draft.x0, draft.x1),
      y: Math.min(draft.y0, draft.y1),
      w: Math.abs(draft.x1 - draft.x0),
      h: Math.abs(draft.y1 - draft.y0),
    }
    setDraft(null)
    if (rect.w >= MIN_DRAWN && rect.h >= MIN_DRAWN) dispatch({ type: 'addFrame', rect })
  }

  const pct = (v: number) => `${Math.round(v * 1e4) / 1e2}%`

  return (
    <div
      ref={stageRef}
      className="relative w-full bg-white shadow-[0_1px_2px_rgba(0,0,0,0.06),0_8px_24px_rgba(0,0,0,0.08)] select-none touch-none overflow-hidden"
      style={{ maxWidth: Math.round(Math.min(1100, 640 * (W / H))), aspectRatio: `${W} / ${H}` }}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault()
        const payload = readTransfer(e.dataTransfer)
        if (payload.files.length || payload.url) onDrop(payload)
      }}
    >
      {template && !templateOnTop && (
        <img src={template.src} alt="" draggable={false} className="absolute inset-0 size-full z-[1] pointer-events-none" />
      )}

      {template &&
        frames.map((f, i) => {
          const photo = photos.find((p) => p.id === f.photoId)
          return (
            <FrameView
              key={f.id}
              frame={f}
              index={i}
              photo={photo}
              placement={photo ? placementCss(f, photo, template) : null}
              tpl={template}
              pickedPhoto={studio.selPhoto}
              dispatch={dispatch}
              onPickFile={() => onPickFileFor(f.id)}
              onContextMenu={(x, y) => onContextMenu(f.id, x, y)}
              onDragOver={() => dragOver !== f.id && setDragOver(f.id)}
              onDragLeave={() => setDragOver((cur) => (cur === f.id ? null : cur))}
              onDrop={(payload) => {
                setDragOver(null)
                onDrop(payload, f.id)
              }}
            />
          )
        })}

      {template && templateOnTop && (
        <img src={template.src} alt="" draggable={false} className="absolute inset-0 size-full z-[3] pointer-events-none" />
      )}

      {frames.map((f, i) => {
        const sel = selFrame === f.id
        const over = dragOver === f.id
        const hasPhoto = !!f.photoId
        return (
          <div
            key={f.id}
            aria-hidden="true"
            className="absolute z-[4] box-border pointer-events-none"
            style={{
              left: pct(f.x),
              top: pct(f.y),
              width: pct(f.w),
              height: pct(f.h),
              borderWidth: over ? 3 : sel ? 2 : hasPhoto ? 0 : 1,
              borderStyle: over || sel ? 'solid' : 'dashed',
              borderColor: over || sel ? '#2F6FEB' : 'rgba(28,28,26,0.4)',
              background: over ? 'rgba(47,111,235,0.18)' : 'transparent',
            }}
          >
            {sel && (
              <span className="absolute left-1.5 top-1.5 px-2 py-0.5 rounded bg-[#2F6FEB] text-white text-xs font-semibold">
                Frame {i + 1}
              </span>
            )}
          </div>
        )
      })}

      {drawing && (
        <div
          className="absolute inset-0 z-[5] cursor-crosshair bg-[rgba(47,111,235,0.06)] touch-none"
          onPointerDown={(e) => {
            drawBox.current = e.currentTarget.getBoundingClientRect()
            const p = rel(e)
            e.currentTarget.setPointerCapture(e.pointerId)
            setDraft({ x0: p.x, y0: p.y, x1: p.x, y1: p.y })
          }}
          onPointerMove={(e) => {
            if (!draft || !drawBox.current) return
            const p = rel(e)
            setDraft({ ...draft, x1: p.x, y1: p.y })
          }}
          onPointerUp={finishDraw}
          onPointerCancel={finishDraw}
        >
          {draft && (
            <div
              className="absolute box-border border-2 border-[#2F6FEB] bg-[rgba(47,111,235,0.15)] pointer-events-none"
              style={{
                left: pct(Math.min(draft.x0, draft.x1)),
                top: pct(Math.min(draft.y0, draft.y1)),
                width: pct(Math.abs(draft.x1 - draft.x0)),
                height: pct(Math.abs(draft.y1 - draft.y0)),
              }}
            />
          )}
        </div>
      )}
    </div>
  )
}
