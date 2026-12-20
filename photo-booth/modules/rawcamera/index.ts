import { requireNativeModule } from 'expo'

const Native = requireNativeModule<{
  probe(outDir: string): Promise<string>
  capture(facing: string, size: string, uri: string, mirror: boolean): Promise<{ width: number; height: number }>
}>('RawCamera')

/**
 * One picture straight from the camera's raw (YUV) frames, upright, saved as a
 * JPEG at `uri` (file://). For a camera whose own JPEG still fails: see
 * RawCameraModule.kt. The camera must not be in use (pause its preview first).
 * `size` is "2560x1440", one of the sizes the camera lists. `mirror` flips the
 * picture like a front camera's preview.
 */
export function captureRaw(facing: 'front' | 'back', size: string, uri: string, mirror: boolean): Promise<{ width: number; height: number }> {
  return Native.capture(facing, size, uri, mirror)
}

/** A diagnostic: tries every raw size the camera lists and reports which answer. */
export function probeCamera(outDir: string): Promise<string> {
  return Native.probe(outDir)
}
