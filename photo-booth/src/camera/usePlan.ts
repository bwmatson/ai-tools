import type { CameraView } from 'expo-camera'
import { File, Paths } from 'expo-file-system'
import Storage from 'expo-sqlite/kv-store'
import { useCallback, useEffect, useLayoutEffect, useReducer, useRef, useState, type RefObject } from 'react'
import { PixelRatio } from 'react-native'
import { captureRaw } from '../../modules/rawcamera'
import { grab } from '../../modules/snapshot'
import { candidates, currentChoice, reducePlan, rememberedValue, startPlan, type Plan, type PlanEvent, type PictureChoice } from './plan.ts'
import { CAPTURE_TIMEOUT_MS, withTimeout } from './withTimeout.ts'

const rememberedKey = (facing: string) => `camera.size.${facing}`

/** Time for the camera to rebind to a new picture size before it is tested. */
const SETTLE_MS = 2000

/** Time for the preview to release the camera before a raw capture opens it. */
const RELEASE_MS = 500

/** In screen mode, time for the guest's overlays to clear from the screen before it is photographed. */
const CLEAR_MS = 250

/** A view whose place in the window can be measured. */
export interface Measurable {
  measureInWindow(callback: (x: number, y: number, width: number, height: number) => void): void
}

export interface Shot {
  uri: string
  width: number
  height: number
}

/** Photographs the live preview where it sits on the screen. */
async function shootScreen(view: Measurable | null): Promise<Shot> {
  if (!view) throw new Error('no camera view to photograph')
  await new Promise((r) => setTimeout(r, CLEAR_MS))
  const region = await new Promise<{ x: number; y: number; width: number; height: number }>((resolve) =>
    view.measureInWindow((x, y, width, height) => {
      const px = PixelRatio.get()
      resolve({ x: x * px, y: y * px, width: width * px, height: height * px })
    }),
  )
  const file = new File(Paths.cache, `grab-${Date.now()}.jpg`)
  const size = await withTimeout(grab(region, file.uri, 90), CAPTURE_TIMEOUT_MS)
  if (!size) throw new Error('no picture')
  return { uri: file.uri, ...size }
}

/** Takes one of the camera's raw frames; `pause` stops the preview meanwhile. */
async function shootRaw(choice: RefObject<PictureChoice | undefined>, facing: string, pause: (paused: boolean) => void): Promise<Shot> {
  const file = new File(Paths.cache, `raw-${Date.now()}.jpg`)
  pause(true)
  try {
    // A moment for the preview to let go of the camera.
    await new Promise((r) => setTimeout(r, RELEASE_MS))
    const size = await withTimeout(captureRaw(facing === 'front' ? 'front' : 'back', choice.current!.size, file.uri, facing === 'front'), CAPTURE_TIMEOUT_MS)
    if (!size) throw new Error('no picture')
    return { uri: file.uri, ...size }
  } finally {
    pause(false)
  }
}

/** The camera's own still. */
async function shootStill(camera: CameraView | null): Promise<Shot> {
  const shot = await withTimeout(camera?.takePictureAsync({ quality: 0.9 }), CAPTURE_TIMEOUT_MS)
  if (!shot) throw new Error('no picture')
  return { uri: shot.uri, width: shot.width, height: shot.height }
}

/**
 * Takes the pictures, and finds out how this camera can take them.
 *
 * The picture size comes from what the camera reports (see plan.ts). While the
 * event is idle the app takes silent test pictures, moving on to the next size
 * each time one fails or hangs, until one works; the last resort is to
 * photograph the live preview on screen, for a camera whose stills never work.
 * What worked is remembered. If captures start failing during a session,
 * `capture` moves on too.
 *
 *   choice    pass to CameraView as `pictureSize` and `ratio`
 *   onReady   pass to CameraView's `onCameraReady`
 *   capture   takes one guest picture (rejects when it fails)
 *   previewActive  false while a raw capture has the camera: pass to CameraView's `active`
 *   screen    true when pictures are taken from the preview: hide overlays while capturing
 *   idle      true while no session is running (the camera is free to test)
 *   area      the view holding the camera, for screen mode
 */
export function useCameraPlan(camera: RefObject<CameraView | null>, area: RefObject<Measurable | null>, facing: string, idle: boolean) {
  const [plan, dispatch] = useReducer(
    (p: Plan | null, a: { type: 'start'; plan: Plan } | PlanEvent): Plan | null => (a.type === 'start' ? a.plan : p && reducePlan(p, a)),
    null,
  )
  const [verified, setVerified] = useState(false)
  // The raw capture needs the camera to itself, so the live preview stops while it runs.
  const [paused, setPaused] = useState(false)
  const [tries, setTries] = useState(0)
  const asked = useRef(false)

  const choice: PictureChoice | undefined = plan ? currentChoice(plan) : undefined
  const choiceRef = useRef(choice)
  useLayoutEffect(() => {
    choiceRef.current = choice
  })

  const remember = useCallback(() => {
    if (choiceRef.current) Storage.setItemSync(rememberedKey(facing), rememberedValue(choiceRef.current))
  }, [facing])

  // The camera may not report its sizes the moment it says it is ready, so ask again until it does.
  const planStarted = useRef(false)
  const ask = useCallback(
    function ask(attempt: number) {
      if (planStarted.current) return
      void camera.current
        ?.getAvailablePictureSizesAsync()
        .then((sizes) => {
          if (planStarted.current) return
          const remembered = Storage.getItemSync(rememberedKey(facing))
          const list = candidates(sizes, remembered)
          if (list.length === 0) throw new Error('no sizes yet')
          console.warn('camera choices', list.map((c) => (c.screen ? 'screen' : c.raw ? `raw ${c.size}` : c.size)).join(' '))
          planStarted.current = true
          // What worked last time is trusted; anything else is tested first.
          setVerified(rememberedValue(list[0]!) === remembered)
          dispatch({ type: 'start', plan: startPlan(list) })
        })
        .catch(() => {
          if (attempt < 60) setTimeout(() => ask(attempt + 1), 1000)
        })
    },
    [camera, facing],
  )
  // Ask as soon as the screen opens, not only on the camera's "ready" event, which can come before anyone listens.
  useEffect(() => {
    if (asked.current) return
    asked.current = true
    ask(0)
  }, [ask])
  const onReady = useCallback(() => {
    ask(0)
  }, [ask])

  /** One picture the way the current choice takes it. */
  const shoot = useCallback(async (): Promise<Shot> => {
    if (choiceRef.current?.screen) return shootScreen(area.current)
    if (choiceRef.current?.raw) return shootRaw(choiceRef, facing, setPaused)
    return shootStill(camera.current)
  }, [camera, area, facing])

  // The silent test: one picture at the current choice, discarded.
  const planned = plan !== null
  const index = plan?.index
  useEffect(() => {
    if (!planned || verified || !idle) return
    let cancelled = false
    const timer = setTimeout(() => {
      void (async () => {
        try {
          const shot = await shoot()
          try {
            new File(shot.uri).delete()
          } catch {
            // A test picture left in the cache is harmless.
          }
          if (cancelled) return
          remember()
          setVerified(true)
        } catch (e) {
          console.warn('camera test failed at', choiceRef.current?.size, choiceRef.current?.screen ? '(screen)' : '', e)
          if (cancelled) return
          dispatch({ type: 'unusable' })
          setTries((n) => n + 1)
        }
      })()
    }, SETTLE_MS)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [planned, index, tries, verified, idle, shoot, remember])

  /** A guest's picture: its outcome steers the choice, so a camera that starts failing changes size. */
  const capture = useCallback(async (): Promise<Shot> => {
    try {
      const shot = await shoot()
      dispatch({ type: 'worked' })
      remember()
      return shot
    } catch (e) {
      dispatch({ type: 'failed' })
      throw e
    }
  }, [shoot, remember])

  return { choice, onReady, capture, screen: choice?.screen === true, previewActive: !paused }
}
