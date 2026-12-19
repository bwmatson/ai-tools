/**
 * A guest's photo from Photos or Drive/files, ready to sit in a frame.
 *
 * Phone photos carry their rotation in EXIF, which Skia ignores when the
 * collage is composed, so the picked file is re-saved upright as a JPEG, and
 * brought down to the size a camera photo gets (long side 3000): a 50 MP photo
 * would otherwise cost the booth's memory for nothing.
 */
import { manipulateAsync, SaveFormat } from 'expo-image-manipulator'
import { pickFromFiles, pickFromPhotos } from '../template/load.ts'
import type { Shot } from '../camera/usePlan.ts'
import { MAX_OUTPUT_SIDE as PICKED_MAX_SIDE } from './outputSize.ts'

export type PhotoSource = 'photos' | 'files'

/** The photo the guest chose, or null if they backed out. */
export async function pickPhoto(source: PhotoSource): Promise<Shot | null> {
  const picked = source === 'photos' ? await pickFromPhotos() : await pickFromFiles('image/*')
  if (!picked) return null
  const upright = await manipulateAsync(picked.uri, [], { format: SaveFormat.JPEG, compress: 0.92 })
  const long = Math.max(upright.width, upright.height)
  if (long <= PICKED_MAX_SIDE) return { uri: upright.uri, width: upright.width, height: upright.height }
  const resize = upright.width >= upright.height ? { width: PICKED_MAX_SIDE } : { height: PICKED_MAX_SIDE }
  const small = await manipulateAsync(upright.uri, [{ resize }], { format: SaveFormat.JPEG, compress: 0.92 })
  return { uri: small.uri, width: small.width, height: small.height }
}
