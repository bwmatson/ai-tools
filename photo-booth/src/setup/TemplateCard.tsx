import { ActivityIndicator, Image, Text, View } from 'react-native'
import type { TemplateInfo } from '../events/config.ts'
import { Button } from '../ui/controls.tsx'

export type TemplateStatus = { kind: 'idle' } | { kind: 'loading' } | { kind: 'error'; message: string }

/** The template with each frame outlined and numbered, as photos will fill them. */
function Preview({ template }: { template: TemplateInfo }) {
  return (
    <View className="w-32 rounded-lg overflow-hidden bg-[#1c2230]" style={{ aspectRatio: template.width / template.height }}>
      <Image source={{ uri: template.file }} resizeMode="stretch" className="absolute inset-0" style={{ width: '100%', height: '100%' }} />
      {template.frames.map((f, i) => (
        <View
          key={i}
          className="absolute border-2 border-accent items-center justify-center"
          style={{ left: `${f.x * 100}%`, top: `${f.y * 100}%`, width: `${f.w * 100}%`, height: `${f.h * 100}%` }}
        >
          <Text className="text-white text-xs font-bold bg-accent px-1 rounded">{i + 1}</Text>
        </View>
      ))}
    </View>
  )
}

function result(t: TemplateInfo): { ok: boolean; text: string } {
  const n = t.frames.length
  const frames = `${n} frame${n === 1 ? '' : 's'} found`
  if (t.detectMode === 'alpha') return { ok: true, text: `✔ ${frames}` }
  if (t.detectMode === 'light') return { ok: true, text: `✔ ${frames} (white areas: no transparency in this PNG)` }
  return { ok: false, text: '✖ No transparent areas. Choose a PNG with transparent windows.' }
}

export function TemplateCard({
  template,
  status,
  onPhotos,
  onFiles,
}: {
  template: TemplateInfo | null
  status: TemplateStatus
  onPhotos: () => void
  onFiles: () => void
}) {
  const r = template ? result(template) : null
  return (
    <View>
      {template ? (
        <View className="flex-row mb-3">
          <Preview template={template} />
          <View className="flex-1 ml-4">
            <Text className="text-ink text-base" numberOfLines={2}>
              {template.name}
            </Text>
            <Text className="text-muted text-sm mt-1">
              {template.width} × {template.height}
            </Text>
            <Text className={`text-base mt-2 ${r?.ok ? 'text-green-400' : 'text-red-400'}`}>{r?.text}</Text>
          </View>
        </View>
      ) : (
        <Text className="text-muted text-base mb-3">No template yet: a PNG whose transparent windows are the photo spots.</Text>
      )}
      {status.kind === 'loading' ? (
        <View className="flex-row items-center mb-3">
          <ActivityIndicator color="#3b82f6" />
          <Text className="text-muted ml-2">Finding the frames…</Text>
        </View>
      ) : null}
      {status.kind === 'error' ? <Text className="text-red-400 text-base mb-3">{status.message}</Text> : null}
      <Button label="Choose from Photos…" variant="primary" onPress={onPhotos} disabled={status.kind === 'loading'} className="mb-2" />
      <Button label="Browse files / Drive…" onPress={onFiles} disabled={status.kind === 'loading'} />
    </View>
  )
}
