import { Paths } from 'expo-file-system'
import { useState } from 'react'
import { ScrollView, Text, View } from 'react-native'
import { probeCamera } from '../modules/rawcamera'
import { Button } from '../src/ui/controls.tsx'

/**
 * A spike, reached by `photobooth://probe` (not linked from anywhere): asks the
 * camera for raw frames at every size, to see whether it can give a full-size
 * picture without the JPEG still that fails on the Magic Mirror.
 */
export default function Probe() {
  const [text, setText] = useState('Make sure no event is open, then run the probe.')
  const [running, setRunning] = useState(false)
  const run = async () => {
    setRunning(true)
    setText('Running…')
    try {
      setText(await probeCamera(Paths.cache.uri.replace('file://', '') + 'camprobe'))
    } catch (e) {
      setText(`Failed: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setRunning(false)
    }
  }
  return (
    <View className="flex-1 bg-mirror p-5" style={{ paddingTop: 60 }}>
      <Button label={running ? 'Running…' : 'Run camera probe'} variant="primary" disabled={running} onPress={() => void run()} />
      <ScrollView className="mt-4">
        <Text className="text-ink" style={{ fontFamily: 'monospace', fontSize: 14 }}>{text}</Text>
      </ScrollView>
    </View>
  )
}
