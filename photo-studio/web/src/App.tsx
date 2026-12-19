import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { ContextMenu, type MenuItem } from './components/ContextMenu.tsx'
import { Inspector } from './components/Inspector.tsx'
import { Sidebar } from './components/Sidebar.tsx'
import { Stage } from './components/Stage.tsx'
import { detectTemplate } from './detectTemplate.ts'
import { canCopyImage, copyPng, download, renderPng } from './exportPng.ts'
import {
  canReadClipboard,
  imageFiles,
  loadImage,
  photoFromFile,
  readClipboardImages,
  resolvePayload,
  sampleTemplate,
  samplePhotos,
  uid,
  type Payload,
} from './images.ts'
import { deleteRecent, loadRecent, saveRecent, type RecentTemplate } from './recent.ts'
import { detectMessage, initialStudio, reduce } from './studio.ts'
import type { Rect, Template } from 'photo-core'
import { btn } from './ui.ts'

const toRects = (frames: Rect[]): Rect[] => frames.map(({ x, y, w, h }) => ({ x, y, w, h }))

export default function App() {
  const [studio, dispatch] = useReducer(reduce, initialStudio)
  const [recent, setRecent] = useState<RecentTemplate[]>([])
  const [menu, setMenu] = useState<{ frameId: string; x: number; y: number } | null>(null)
  const frameInput = useRef<HTMLInputElement>(null)
  const pendingFrame = useRef<string | null>(null)
  /** Counts detections, so a slow one finishing after a newer one is ignored. */
  const detecting = useRef(0)
  const templateBlob = useRef<Blob | null>(null)
  /** The recent-templates record of the template on the stage (not set for the sample). */
  const current = useRef<RecentTemplate | null>(null)
  const latest = useRef(studio)
  useEffect(() => {
    latest.current = studio
  })

  useEffect(() => {
    loadRecent().then(setRecent, () => {})
  }, [])

  const remember = useCallback((item: RecentTemplate) => {
    current.current = item
    saveRecent(item).then(setRecent, () => {})
  }, [])

  const removeRecent = useCallback((item: RecentTemplate) => {
    // The open template stays on the stage but is no longer tracked: edits must not re-add it.
    if (current.current?.id === item.id) current.current = null
    deleteRecent(item.id).then(setRecent, () => {})
  }, [])

  /** Finds the frames of `source` (in the browser); applies them via `apply`. */
  const detect = useCallback(
    async (source: Blob, apply: (rects: Rect[], onTop: boolean, message: string) => void) => {
      const run = ++detecting.current
      try {
        const result = await detectTemplate(source)
        if (run !== detecting.current) return
        apply(result.frames, result.mode !== 'light', detectMessage(result.mode, result.frames.length))
      } catch (e) {
        if (run !== detecting.current) return
        apply(
          [],
          true,
          `Could not detect frames (${e instanceof Error ? e.message : 'unknown error'}). Choose Draw frame and drag a box over each photo spot.`,
        )
      }
    },
    [],
  )

  /** Puts a template on the stage: from a recent record (frames as last left), or by detecting its frames. */
  const setTemplate = useCallback(
    async (source: Blob, name: string, from?: RecentTemplate) => {
      const src = URL.createObjectURL(source)
      try {
        const img = await loadImage(src)
        const template: Template = { src, w: img.naturalWidth, h: img.naturalHeight, name }
        templateBlob.current = source
        if (from) {
          current.current = null
          dispatch({
            type: 'template',
            template,
            rects: from.rects,
            templateOnTop: from.templateOnTop,
            message: `Opened ${name} with its ${from.rects.length} saved frame${from.rects.length === 1 ? '' : 's'}.`,
          })
          remember({ ...from, usedAt: Date.now() })
          return
        }
        current.current = null
        await detect(source, (rects, templateOnTop, message) => {
          dispatch({ type: 'template', template, rects, templateOnTop, message })
          if (name !== SAMPLE) {
            remember({ id: uid('r') + Date.now(), name, blob: source, rects, templateOnTop, usedAt: Date.now() })
          }
        })
      } catch {
        dispatch({ type: 'message', message: 'That file could not be opened as an image.' })
      }
    },
    [detect, remember],
  )

  const startSample = useCallback(async () => setTemplate(await sampleTemplate(), SAMPLE), [setTemplate])

  useEffect(() => {
    void startSample()
  }, [startSample])

  // Keep the saved frames of the open template in step with edits (drawn, deleted, layer toggled).
  useEffect(() => {
    const item = current.current
    if (!item) return
    const timer = setTimeout(() => {
      if (current.current !== item) return // removed from the list, or another template opened
      remember({ ...item, rects: toRects(studio.frames), templateOnTop: studio.templateOnTop })
    }, 600)
    return () => clearTimeout(timer)
  }, [studio.frames, studio.templateOnTop, remember])

  const addFiles = useCallback(async (files: File[], frameId?: string) => {
    if (!files.length) return
    const photos = await Promise.all(files.map(photoFromFile))
    dispatch({ type: 'addPhotos', photos, frameId })
  }, [])

  const addPayload = useCallback(
    async (payload: Payload, frameId?: string) => {
      try {
        await addFiles(await resolvePayload(payload), frameId)
      } catch (e) {
        dispatch({
          type: 'message',
          message: `Could not add that image${e instanceof Error ? `: ${e.message}` : ''}. Save it to a file and drop that instead.`,
        })
      }
    },
    [addFiles],
  )

  // Paste an image (a screenshot, "Copy image") anywhere: into the selected frame, else the empty frames.
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const target = e.target instanceof Element ? e.target : null
      if (target?.closest('input, textarea, [contenteditable]')) return
      const files = imageFiles(e.clipboardData?.files)
      if (!files.length) return
      e.preventDefault()
      void addFiles(files, latest.current.selFrame ?? undefined)
    }
    document.addEventListener('paste', onPaste)
    return () => document.removeEventListener('paste', onPaste)
  }, [addFiles])

  const closeMenu = useCallback(() => setMenu(null), [])

  const pasteInto = useCallback(
    async (frameId: string) => {
      try {
        const files = await readClipboardImages()
        if (!files.length) {
          dispatch({ type: 'message', message: 'There is no image on the clipboard.' })
          return
        }
        await addFiles(files, frameId)
      } catch {
        dispatch({
          type: 'message',
          message: 'The browser would not let the page read the clipboard. Select the frame and press Ctrl+V instead.',
        })
      }
    },
    [addFiles],
  )

  const menuItems = (frameId: string): MenuItem[] => {
    const frame = studio.frames.find((f) => f.id === frameId)
    const hasPhoto = !!frame?.photoId
    return [
      {
        label: 'Paste image',
        disabled: !canReadClipboard(),
        onSelect: () => void pasteInto(frameId),
      },
      {
        label: hasPhoto ? 'Replace with file…' : 'Choose file…',
        onSelect: () => {
          pendingFrame.current = frameId
          frameInput.current?.click()
        },
      },
      { label: 'Fit photo', disabled: !hasPhoto, onSelect: () => dispatch({ type: 'fit', frameId }) },
      { label: 'Remove photo', disabled: !hasPhoto, onSelect: () => dispatch({ type: 'removePhoto', frameId }) },
      { label: 'Delete frame', danger: true, onSelect: () => dispatch({ type: 'deleteFrame', id: frameId }) },
    ]
  }

  const render = () => renderPng(studio.template!, studio.frames, studio.photos, studio.templateOnTop)

  const exportPng = async () => {
    if (!studio.template) return
    try {
      const out = await render()
      download(out.blob, 'photo-template.png')
      dispatch({ type: 'message', message: `Exported photo-template.png at ${out.width} × ${out.height} px.` })
    } catch (e) {
      dispatch({ type: 'message', message: e instanceof Error ? e.message : 'Export failed.' })
    }
  }

  const copyToClipboard = async () => {
    if (!studio.template) return
    try {
      await copyPng(render().then((out) => out.blob))
      dispatch({ type: 'message', message: 'Copied the image to the clipboard.' })
    } catch (e) {
      dispatch({
        type: 'message',
        message: `Could not copy to the clipboard${e instanceof Error ? ` (${e.message})` : ''}. Browsers only allow it on https or localhost; use Export PNG instead.`,
      })
    }
  }

  return (
    <div className="min-h-screen flex flex-col bg-[#F3F3F0]">
      <header className="flex items-center justify-between gap-4 flex-wrap px-6 py-3.5 bg-white border-b border-[#E2E2DC]">
        <div className="flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="size-7" />
          <h1 className="m-0 text-lg font-semibold tracking-tight">Photo Studio</h1>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <button type="button" className={btn} onClick={() => dispatch({ type: 'toggleLayer' })}>
            {studio.templateOnTop ? 'Template on top' : 'Photos on top'}
          </button>
          <button
            type="button"
            className={btn}
            disabled={!studio.template || !canCopyImage()}
            title={canCopyImage() ? undefined : 'Copying images needs https or localhost'}
            onClick={copyToClipboard}
          >
            Add to Clipboard
          </button>
          <button
            type="button"
            disabled={!studio.template}
            onClick={exportPng}
            className="min-h-10 px-4 rounded-lg bg-[#2F6FEB] text-white text-sm font-semibold cursor-pointer hover:bg-[#1F55C4] disabled:opacity-50"
          >
            Export PNG
          </button>
        </div>
      </header>

      <div className="flex-1 flex flex-wrap items-stretch">
        <Sidebar
          studio={studio}
          dispatch={dispatch}
          onTemplateFile={(file) => void setTemplate(file, file.name)}
          onUseSample={() => void startSample()}
          onAutoDetect={() => {
            if (templateBlob.current)
              void detect(templateBlob.current, (rects, templateOnTop, message) =>
                dispatch({ type: 'redetect', rects, templateOnTop, message }),
              )
          }}
          onAddFiles={(files) => void addFiles(files)}
          onAddSamples={() => void samplePhotos().then((photos) => dispatch({ type: 'addPhotos', photos }))}
          recent={recent}
          onOpenRecent={(item) => void setTemplate(item.blob, item.name, item)}
          onRemoveRecent={removeRecent}
        />
        <main className="flex-[999_1_560px] min-w-0 box-border px-6 py-8 flex flex-col items-center gap-4">
          <Stage
            studio={studio}
            dispatch={dispatch}
            onPickFileFor={(frameId) => {
              pendingFrame.current = frameId
              frameInput.current?.click()
            }}
            onContextMenu={(frameId, x, y) => setMenu({ frameId, x, y })}
            onDrop={(payload, frameId) => void addPayload(payload, frameId)}
          />
          <div className="w-full" style={{ maxWidth: Math.round(Math.min(1100, 640 * ((studio.template?.w ?? 1200) / (studio.template?.h ?? 800)))) }}>
            <Inspector studio={studio} dispatch={dispatch} />
          </div>
          <input
            ref={frameInput}
            type="file"
            accept="image/*"
            tabIndex={-1}
            aria-hidden="true"
            className="absolute size-px opacity-0 pointer-events-none"
            onChange={(e) => {
              const file = imageFiles(e.target.files)[0]
              e.target.value = ''
              const frameId = pendingFrame.current
              pendingFrame.current = null
              if (file && frameId) void addFiles([file], frameId)
            }}
          />
        </main>
      </div>
      {menu && <ContextMenu x={menu.x} y={menu.y} items={menuItems(menu.frameId)} onClose={closeMenu} />}
    </div>
  )
}

const SAMPLE = 'Sample template'
