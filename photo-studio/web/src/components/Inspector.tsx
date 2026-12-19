import { MAX_ZOOM } from 'photo-core'
import type { Action, Studio } from '../studio.ts'
import { btn } from '../ui.ts'

export function Inspector({ studio, dispatch }: { studio: Studio; dispatch: (a: Action) => void }) {
  const index = studio.frames.findIndex((f) => f.id === studio.selFrame)
  const frame = studio.frames[index]
  return (
    <div className="w-full box-border flex items-center gap-3 flex-wrap min-h-15 px-3.5 py-2.5 rounded-[10px] bg-white border border-[#E2E2DC]">
      {frame ? (
        <div className="flex items-center gap-3 flex-wrap w-full">
          <span className="text-sm font-semibold">Frame {index + 1}</span>
          <label className="flex items-center gap-2.5 flex-[1_1_220px] text-[13px] text-[#5F5F58]">
            Zoom
            <input
              type="range"
              min={100}
              max={MAX_ZOOM * 100}
              step={1}
              value={Math.round(frame.zoom * 100)}
              disabled={!frame.photoId}
              onChange={(e) => dispatch({ type: 'zoom', frameId: frame.id, zoom: Number(e.target.value) / 100 })}
              className="flex-1 min-w-24 accent-[#2F6FEB]"
            />
            <span className="min-w-11 text-right text-[#1C1C1A] tabular-nums">{Math.round(frame.zoom * 100)}%</span>
          </label>
          <button type="button" className={btn} disabled={!frame.photoId} onClick={() => dispatch({ type: 'fit', frameId: frame.id })}>
            Fit
          </button>
          <button type="button" className={btn} disabled={!frame.photoId} onClick={() => dispatch({ type: 'removePhoto', frameId: frame.id })}>
            Remove photo
          </button>
          <button
            type="button"
            className={`${btn} !border-[#E5C5C0] !text-[#A3321F]`}
            onClick={() => dispatch({ type: 'deleteFrame', id: frame.id })}
          >
            Delete frame
          </button>
        </div>
      ) : (
        <p className="m-0 text-sm leading-snug text-[#5F5F58]">
          Paste or drop an image onto a frame · drag inside a frame to move its photo · scroll or use the slider to zoom · arrow keys nudge, + / − zoom.
          Photos always cover their frame and never spill outside it.
        </p>
      )}
    </div>
  )
}
