/**
 * Picking a template and finding its frames, on the device.
 *
 * - From Photos (the default): Android's photo picker, the same images Google
 *   Photos shows — including a PNG downloaded from Drive in the Drive app.
 *   `quality: 1` without editing makes expo-image-picker copy the file as is,
 *   so the PNG keeps its transparency.
 * - From files: the system file browser, where Google Drive is listed, to pick
 *   the PNG straight from Drive.
 *
 * Skia decodes the PNG and draws it at detection size; photo-core finds the
 * frames in those pixels — the same detector photo-studio runs.
 */
import { AlphaType, ColorType, FilterMode, MipmapMode, Skia } from '@shopify/react-native-skia'
import * as DocumentPicker from 'expo-document-picker'
import { File } from 'expo-file-system'
import * as ImagePicker from 'expo-image-picker'
import { detectFrames, detectSize, type Pixels } from 'photo-core'
import type { TemplateInfo } from '../events/config.ts'
import { isPng } from './png.ts'

export class TemplateError extends Error {}

export interface Picked {
  uri: string
  name: string
}

export async function pickFromPhotos(): Promise<Picked | null> {
  const result = await ImagePicker.launchImageLibraryAsync({
    mediaTypes: ['images'],
    allowsEditing: false,
    quality: 1,
    exif: false,
  })
  const asset = result.canceled ? undefined : result.assets[0]
  return asset ? { uri: asset.uri, name: asset.fileName ?? 'template.png' } : null
}

/** `type`: the MIME type to offer; the template must be a PNG, a guest's photo may be any image. */
export async function pickFromFiles(type = 'image/png'): Promise<Picked | null> {
  const result = await DocumentPicker.getDocumentAsync({ type, copyToCacheDirectory: true, multiple: false })
  const asset = result.canceled ? undefined : result.assets[0]
  return asset ? { uri: asset.uri, name: asset.name } : null
}

/** The template's pixels at detection size (long side 480). */
function pixelsAtDetectionSize(bytes: Uint8Array): { pixels: Pixels; width: number; height: number } {
  const image = Skia.Image.MakeImageFromEncoded(Skia.Data.fromBytes(bytes))
  if (!image) throw new TemplateError('That file could not be read as an image.')
  const width = image.width()
  const height = image.height()
  const size = detectSize(width, height)
  const info = { width: size.width, height: size.height, colorType: ColorType.RGBA_8888, alphaType: AlphaType.Unpremul }
  const surface = Skia.Surface.MakeOffscreen(size.width, size.height)
  let data: Float32Array | Uint8Array | null = null
  if (surface) {
    const canvas = surface.getCanvas()
    canvas.clear(Skia.Color('transparent'))
    canvas.drawImageRectOptions(
      image,
      Skia.XYWHRect(0, 0, width, height),
      Skia.XYWHRect(0, 0, size.width, size.height),
      FilterMode.Linear,
      MipmapMode.Linear,
    )
    surface.flush()
    data = surface.makeImageSnapshot().readPixels(0, 0, info)
  }
  if (!(data instanceof Uint8Array)) {
    // No offscreen surface: read every pixel and let photo-core shrink them.
    const full = image.readPixels(0, 0, { ...info, width, height })
    if (!(full instanceof Uint8Array)) throw new TemplateError('The image’s pixels could not be read.')
    return { pixels: { width, height, data: full }, width, height }
  }
  return { pixels: { width: size.width, height: size.height, data }, width, height }
}

/** Reads a picked PNG and finds its frames. Throws TemplateError with a message for the operator. */
export async function loadTemplate(picked: Picked): Promise<TemplateInfo> {
  const bytes = await new File(picked.uri).bytes()
  if (!isPng(bytes)) {
    throw new TemplateError('That file is not a PNG. Choose a PNG template with transparent windows.')
  }
  const { pixels, width, height } = pixelsAtDetectionSize(bytes)
  const { mode, frames } = detectFrames(pixels)
  return { file: picked.uri, name: picked.name, width, height, detectMode: mode, frames }
}
