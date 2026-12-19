import { Image } from 'expo-image'
import { coverScale } from 'photo-core'
import { useLayoutEffect, useRef, useState } from 'react'
import { PanResponder, Text, View, type GestureResponderEvent } from 'react-native'
import { frameAt, type ReviewAction, type ReviewState } from './state.ts'

// A held finger drifts: allow some movement before a hold turns into a pan.
export const LIFT_MS = 350
const MOVE_SLOP = 24

type Mode = 'idle' | 'pending' | 'pan' | 'pinch' | 'lift'

interface Touch {
  x: number
  y: number
}

const touchesOf = (e: GestureResponderEvent): Touch[] => e.nativeEvent.touches.map((t) => ({ x: t.locationX, y: t.locationY }))
const dist = (a: Touch, b: Touch) => Math.hypot(a.x - b.x, a.y - b.y)
const mid = (a: Touch, b: Touch): Touch => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 })

/**
 * The template with the guests' photos in its frames. One finger pans the
 * photo, two fingers pinch it, and holding a photo lifts it so it can be
 * dropped on another frame to swap. The rules (a photo covers its frame, zoom
 * limits) are photo-core's, applied by the reducer; this only turns touches
 * into actions.
 */
export function FrameView({
  review,
  dispatch,
  templateUri,
  width,
  onTap,
}: {
  review: ReviewState
  dispatch: (a: ReviewAction) => void
  templateUri: string
  /** Width on screen in dp; the height follows the template's shape. */
  width: number
  /** A tap (no drag) on a frame; the caller may use it, for the Swap button. */
  onTap?: (frameId: string) => void
}) {
  const scale = width / review.tpl.w
  const height = review.tpl.h * scale
  const [lifted, setLifted] = useState<{ photoId: string; at: Touch; over: string | null } | null>(null)

  // The responder is made once, so it reads the latest props through a ref.
  const live = useRef({ review, dispatch, scale, onTap })
  useLayoutEffect(() => {
    live.current = { review, dispatch, scale, onTap }
  })
  const g = useRef({
    mode: 'idle' as Mode,
    frameId: null as string | null,
    start: { x: 0, y: 0 } as Touch,
    last: { x: 0, y: 0 } as Touch,
    pinch0: 0,
    zoom0: 1,
    timer: undefined as ReturnType<typeof setTimeout> | undefined,
  })

  // The refs are read only inside the touch handlers below, never while rendering.
  // oxlint-disable-next-line react/refs
  const [responder] = useState(() => {
    const toTemplate = (p: Touch) => {
      const { scale } = live.current
      return { x: p.x / scale, y: p.y / scale }
    }
    const finish = (e: GestureResponderEvent) => {
      const s = g.current
      clearTimeout(s.timer)
      if (s.mode === 'lift' && s.frameId) {
        const t = toTemplate(touchesOf(e)[0] ?? s.last)
        const target = frameAt(live.current.review, t.x, t.y)
        if (target && target.id !== s.frameId) live.current.dispatch({ type: 'swap', a: s.frameId, b: target.id })
      }
      if (s.mode === 'pending' && s.frameId) live.current.onTap?.(s.frameId)
      s.mode = 'idle'
      setLifted(null)
    }
    return PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: (e) => {
        const s = g.current
        const p = touchesOf(e)[0]!
        const t = toTemplate(p)
        const frame = frameAt(live.current.review, t.x, t.y)
        s.start = s.last = p
        s.frameId = frame?.id ?? null
        s.mode = 'pending'
        if (!frame) return
        live.current.dispatch({ type: 'select', id: frame.id })
        s.timer = setTimeout(() => {
          if (s.mode === 'pending' && frame.photoId) {
            s.mode = 'lift'
            setLifted({ photoId: frame.photoId, at: s.last, over: null })
          }
        }, LIFT_MS)
      },
      onPanResponderMove: (e) => {
        const s = g.current
        const ts = touchesOf(e)
        const { review, dispatch, scale } = live.current
        if (!s.frameId) return

        if (ts.length >= 2) {
          const [a, b] = [ts[0]!, ts[1]!]
          clearTimeout(s.timer)
          if (s.mode !== 'pinch') {
            // Pinch starts from the photo's current zoom, with its own distance as the baseline.
            s.mode = 'pinch'
            s.pinch0 = dist(a, b) || 1
            s.zoom0 = review.frames.find((f) => f.id === s.frameId)?.zoom ?? 1
            s.last = mid(a, b)
            setLifted(null)
            return
          }
          const frame = review.frames.find((f) => f.id === s.frameId)
          const c = mid(a, b)
          if (frame) {
            const origin = { x: frame.x * review.tpl.w, y: frame.y * review.tpl.h }
            dispatch({ type: 'zoom', id: frame.id, zoom: (s.zoom0 * dist(a, b)) / s.pinch0, cx: c.x / scale - origin.x, cy: c.y / scale - origin.y })
            dispatch({ type: 'pan', id: frame.id, dx: (c.x - s.last.x) / scale, dy: (c.y - s.last.y) / scale })
          }
          s.last = c
          return
        }

        const p = ts[0]!
        if (s.mode === 'pending' && Math.hypot(p.x - s.start.x, p.y - s.start.y) > MOVE_SLOP) {
          clearTimeout(s.timer)
          s.mode = 'pan'
        }
        if (s.mode === 'pan') dispatch({ type: 'pan', id: s.frameId, dx: (p.x - s.last.x) / scale, dy: (p.y - s.last.y) / scale })
        if (s.mode === 'lift') {
          const t = { x: p.x / scale, y: p.y / scale }
          const over = frameAt(review, t.x, t.y)?.id ?? null
          setLifted((l) => (l ? { ...l, at: p, over } : l))
        }
        s.last = p
      },
      onPanResponderRelease: finish,
      onPanResponderTerminate: finish,
    })
  })

  return (
    <View style={{ width, height }}>
      {review.frames.map((f) => {
        const size = f.photoId ? review.sizes[f.photoId] : undefined
        const s = size ? coverScale(f, size, review.tpl) * f.zoom * scale : 0
        return (
          <View
            key={f.id}
            style={{
              position: 'absolute',
              left: f.x * width,
              top: f.y * height,
              width: f.w * width,
              height: f.h * height,
              overflow: 'hidden',
              backgroundColor: '#1a1d24',
            }}
          >
            {f.photoId && size ? (
              <Image
                source={{ uri: f.photoId }}
                style={{ position: 'absolute', left: f.px * scale, top: f.py * scale, width: size.w * s, height: size.h * s }}
                contentFit="fill"
                recyclingKey={f.photoId}
              />
            ) : (
              <View pointerEvents="none" className="flex-1 items-center justify-center">
                <Text style={{ color: '#5b6374', fontSize: Math.max(24, Math.min(f.w * width, f.h * height) * 0.35) }}>＋</Text>
              </View>
            )}
          </View>
        )
      })}

      <Image source={{ uri: templateUri }} style={{ position: 'absolute', left: 0, top: 0, width, height }} contentFit="fill" pointerEvents="none" />

      {/* Selection and drop-target outlines sit above the template so they're always visible. */}
      {review.frames.map((f) => {
        const selected = f.id === review.selectedId
        const target = lifted?.over === f.id && lifted.photoId !== f.photoId
        if (!selected && !target) return null
        return (
          <View
            key={`o-${f.id}`}
            pointerEvents="none"
            style={{
              position: 'absolute',
              left: f.x * width,
              top: f.y * height,
              width: f.w * width,
              height: f.h * height,
              borderWidth: 3,
              borderColor: target ? '#f59e0b' : '#3b82f6',
            }}
          />
        )
      })}

      {lifted ? (
        <Image
          source={{ uri: lifted.photoId }}
          pointerEvents="none"
          style={{ position: 'absolute', left: lifted.at.x - 50, top: lifted.at.y - 50, width: 100, height: 100, borderRadius: 12, borderWidth: 3, borderColor: '#f59e0b', opacity: 0.9 }}
          contentFit="cover"
        />
      ) : null}

      <View style={{ position: 'absolute', left: 0, top: 0, width, height }} {...responder.panHandlers} />
    </View>
  )
}
