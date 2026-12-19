/**
 * Renders the finished picture: each photo clipped to its frame at the
 * guest's zoom and position, the template (with its transparent windows) laid
 * on top, saved as a JPEG for the outbox. Skia draws it off screen, at the
 * template's own resolution, capped so a huge template doesn't exhaust memory.
 */
import { ClipOp, ImageFormat, Skia, type SkImage } from '@shopify/react-native-skia'
import { File } from 'expo-file-system'
import { coverScale } from 'photo-core'
import { JPEG_QUALITY, outputSize } from './outputSize.ts'
import type { ReviewState } from './state.ts'

const decode = async (uri: string): Promise<SkImage> => {
  const image = Skia.Image.MakeImageFromEncoded(Skia.Data.fromBytes(await new File(uri).bytes()))
  if (!image) throw new Error(`Could not read ${uri}`)
  return image
}

export async function composePicture(review: ReviewState, templateUri: string, target: File): Promise<string> {
  const out = outputSize(review.tpl)
  const surface = Skia.Surface.MakeOffscreen(out.w, out.h)
  if (!surface) throw new Error('Could not create the picture')
  const canvas = surface.getCanvas()
  const paint = Skia.Paint()
  paint.setAntiAlias(true)
  canvas.clear(Skia.Color('white'))

  const cache = new Map<string, SkImage>()
  for (const frame of review.frames) {
    const size = frame.photoId ? review.sizes[frame.photoId] : undefined
    if (!frame.photoId || !size) continue
    let image = cache.get(frame.photoId)
    if (!image) cache.set(frame.photoId, (image = await decode(frame.photoId)))

    // Placement is in template pixels; the photo's drawn scale is cover-scale × zoom.
    const s = coverScale(frame, size, review.tpl) * frame.zoom * out.scale
    const left = frame.x * review.tpl.w * out.scale
    const top = frame.y * review.tpl.h * out.scale
    canvas.save()
    canvas.clipRect(Skia.XYWHRect(left, top, frame.w * out.w, frame.h * out.h), ClipOp.Intersect, true)
    canvas.drawImageRect(
      image,
      Skia.XYWHRect(0, 0, image.width(), image.height()),
      // The photo is placed by its recorded size; if Skia decoded it at another size the ratio absorbs it.
      // One pixel bigger all round: a photo whose edge lands between pixels would otherwise blend with the white behind it (the clip still holds it to the frame).
      Skia.XYWHRect(left + frame.px * out.scale - 1, top + frame.py * out.scale - 1, size.w * s + 2, size.h * s + 2),
      paint,
    )
    canvas.restore()
  }

  const template = await decode(templateUri)
  canvas.drawImageRect(template, Skia.XYWHRect(0, 0, template.width(), template.height()), Skia.XYWHRect(0, 0, out.w, out.h), paint)

  surface.flush()
  const bytes = surface.makeImageSnapshot().encodeToBytes(ImageFormat.JPEG, JPEG_QUALITY)
  if (target.exists) target.delete()
  target.create({ intermediates: true })
  target.write(bytes)
  return target.uri
}
