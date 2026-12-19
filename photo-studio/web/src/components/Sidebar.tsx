import { btn, btnDark, hiddenInput, hint, sectionTitle } from '../ui.ts'
import type { Studio } from '../studio.ts'
import type { Action } from '../studio.ts'
import { imageFiles } from '../images.ts'
import type { RecentTemplate } from '../recent.ts'
import { useEffect, useMemo } from 'react'

interface Props {
  studio: Studio
  dispatch: (a: Action) => void
  onTemplateFile: (file: File) => void
  onUseSample: () => void
  onAutoDetect: () => void
  onAddFiles: (files: File[]) => void
  onAddSamples: () => void
  recent: RecentTemplate[]
  onOpenRecent: (item: RecentTemplate) => void
  onRemoveRecent: (item: RecentTemplate) => void
}

export function Sidebar({ studio, dispatch, onTemplateFile, onUseSample, onAutoDetect, onAddFiles, onAddSamples, recent, onOpenRecent, onRemoveRecent }: Props) {
  const { template, frames, photos, selFrame, selPhoto, drawing, message } = studio
  const inUse = new Set(frames.map((f) => f.photoId))

  return (
    <aside className="flex flex-col gap-6 flex-[1_1_300px] min-w-0 box-border p-5 bg-white border-r border-[#E2E2DC] max-w-full lg:max-w-[380px]">
      <section className="flex flex-col gap-2.5">
        <h2 className={sectionTitle}>1 · Template</h2>
        <div className="flex gap-2 flex-wrap">
          <label className={btnDark}>
            Upload template
            <input
              type="file"
              accept="image/*"
              className={hiddenInput}
              onChange={(e) => {
                const file = e.target.files?.[0]
                e.target.value = ''
                if (file) onTemplateFile(file)
              }}
            />
          </label>
          <button type="button" className={btn} onClick={onUseSample}>
            Use sample
          </button>
        </div>
        {recent.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <h3 className="m-0 text-xs font-medium text-[#5F5F58]">Recent</h3>
            <div className="grid grid-cols-3 gap-2">
              {recent.map((r) => (
                <RecentThumb
                  key={r.id}
                  item={r}
                  active={template?.name === r.name}
                  onOpen={onOpenRecent}
                  onRemove={onRemoveRecent}
                />
              ))}
            </div>
          </div>
        )}
        <p className={hint}>
          {template
            ? `${template.name} · ${template.w} × ${template.h} px. PNGs with transparent windows are detected best.`
            : 'Loading…'}
        </p>
      </section>

      <section className="flex flex-col gap-2.5">
        <h2 className={sectionTitle}>2 · Photo frames</h2>
        <div className="flex gap-2 flex-wrap">
          <button type="button" className={btn} onClick={onAutoDetect} disabled={!template}>
            Auto-detect
          </button>
          <button
            type="button"
            aria-pressed={drawing}
            onClick={() => dispatch({ type: 'toggleDraw' })}
            className={`min-h-10 px-3 border rounded-lg text-sm font-medium cursor-pointer ${
              drawing ? 'bg-[#2F6FEB] text-white border-[#2F6FEB]' : 'bg-white text-[#1C1C1A] border-[#D6D6CF]'
            }`}
          >
            {drawing ? 'Done drawing' : 'Draw frame'}
          </button>
          <button type="button" className={btn} onClick={() => dispatch({ type: 'clearFrames' })}>
            Clear
          </button>
        </div>
        <div className="flex flex-col gap-1">
          {frames.map((f, i) => {
            const photo = photos.find((p) => p.id === f.photoId)
            const label = `Frame ${i + 1}`
            return (
              <div
                key={f.id}
                className={`flex items-center gap-1 rounded-lg ${selFrame === f.id ? 'bg-[#EEF3FD]' : ''}`}
              >
                <button
                  type="button"
                  onClick={() => dispatch({ type: 'selectFrame', id: f.id })}
                  className="flex-1 min-w-0 flex items-center gap-2.5 min-h-11 px-2.5 border-0 bg-transparent text-left cursor-pointer"
                >
                  <span className="inline-flex items-center justify-center size-6 rounded-md bg-[#1C1C1A] text-white text-xs font-semibold">
                    {i + 1}
                  </span>
                  <span className="flex flex-col min-w-0">
                    <span className="text-sm font-medium">{label}</span>
                    <span className="text-xs text-[#5F5F58] truncate">
                      {photo ? `${photo.name} · ${Math.round(f.zoom * 100)}%` : 'Empty'}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  aria-label={`Delete ${label}`}
                  onClick={() => dispatch({ type: 'deleteFrame', id: f.id })}
                  className="flex items-center justify-center size-11 border-0 bg-transparent text-[#5F5F58] cursor-pointer"
                >
                  ✕
                </button>
              </div>
            )
          })}
          {frames.length === 0 && (
            <p className={hint}>No frames yet. Use Auto-detect, or Draw frame and drag a box on the template.</p>
          )}
        </div>
      </section>

      <section className="flex flex-col gap-2.5">
        <h2 className={sectionTitle}>3 · Photos</h2>
        <div className="flex gap-2 flex-wrap">
          <label className={btnDark}>
            Add photos
            <input
              type="file"
              accept="image/*"
              multiple
              className={hiddenInput}
              onChange={(e) => {
                const files = imageFiles(e.target.files)
                e.target.value = ''
                onAddFiles(files)
              }}
            />
          </label>
          <button type="button" className={btn} onClick={onAddSamples}>
            Add samples
          </button>
        </div>
        <div
          className="grid grid-cols-3 gap-2 min-h-24 p-2 border border-dashed border-[#C9C9C1] rounded-[10px] bg-[#FAFAF8]"
          onDragOver={(e) => {
            if (e.dataTransfer.types.includes('Files')) e.preventDefault()
          }}
          onDrop={(e) => {
            const files = imageFiles(e.dataTransfer.files)
            if (!files.length) return
            e.preventDefault()
            onAddFiles(files)
          }}
        >
          {photos.map((p) => (
            <button
              key={p.id}
              type="button"
              draggable
              aria-pressed={selPhoto === p.id}
              aria-label={`${p.name}${inUse.has(p.id) ? ', in use' : ''}. Drag onto a frame, or select then click a frame.`}
              onDragStart={(e) => {
                e.dataTransfer.setData('text/plain', `photo:${p.id}`)
                e.dataTransfer.effectAllowed = 'copy'
              }}
              onClick={() => dispatch({ type: 'selectPhoto', id: selPhoto === p.id ? null : p.id })}
              className={`relative aspect-square p-0 border-2 rounded-lg overflow-hidden bg-[#E8E6E0] cursor-grab hover:border-[#9A9A92] ${
                selPhoto === p.id ? 'border-[#2F6FEB]' : 'border-[#E2E2DC]'
              }`}
            >
              <img src={p.src} alt="" draggable={false} className="size-full object-cover block pointer-events-none" />
              {inUse.has(p.id) && (
                <span className="absolute right-1 bottom-1 px-1.5 py-0.5 rounded bg-[rgba(28,28,26,0.82)] text-white text-[11px] font-medium">
                  In use
                </span>
              )}
            </button>
          ))}
          {photos.length === 0 && (
            <p className={`${hint} col-span-full self-center text-center`}>Drop photo files here, or use Add photos.</p>
          )}
        </div>
        <p className={hint}>Drag a photo onto a frame. On touch screens, tap a photo, then tap a frame.</p>
      </section>

      <div
        role="status"
        aria-live="polite"
        className="mt-auto px-3 py-2.5 rounded-lg bg-[#EEF3FD] text-[#1F3E7A] text-[13px] leading-snug"
      >
        {message}
      </div>
    </aside>
  )
}

function RecentThumb({
  item,
  active,
  onOpen,
  onRemove,
}: {
  item: RecentTemplate
  active: boolean
  onOpen: (r: RecentTemplate) => void
  onRemove: (r: RecentTemplate) => void
}) {
  const src = useMemo(() => URL.createObjectURL(item.blob), [item.blob])
  useEffect(() => () => URL.revokeObjectURL(src), [src])
  return (
    <div className="group relative">
      <button
        type="button"
        onClick={() => onOpen(item)}
        aria-label={`Open recent template ${item.name}`}
        aria-pressed={active}
        title={item.name}
        className={`block w-full aspect-[4/3] p-0.5 border-2 rounded-lg overflow-hidden bg-[#F1ECE2] cursor-pointer hover:border-[#9A9A92] ${
          active ? 'border-[#2F6FEB]' : 'border-[#E2E2DC]'
        }`}
      >
        <img src={src} alt="" draggable={false} className="size-full object-contain block pointer-events-none" />
      </button>
      <button
        type="button"
        onClick={() => onRemove(item)}
        aria-label={`Remove ${item.name} from recent templates`}
        title="Remove from recent"
        className="absolute -right-1.5 -top-1.5 flex items-center justify-center size-6 rounded-full border border-[#D6D6CF] bg-white text-[#5F5F58] text-xs cursor-pointer opacity-0 group-hover:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100 hover:text-[#A3321F]"
      >
        ✕
      </button>
    </div>
  )
}
