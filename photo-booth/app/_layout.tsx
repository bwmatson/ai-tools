import '../global.css'
import { Stack } from 'expo-router'
import { StatusBar } from 'expo-status-bar'
import { GestureHandlerRootView } from 'react-native-gesture-handler'
import { SafeAreaProvider } from 'react-native-safe-area-context'
import { useKioskMode } from '../src/kiosk/kiosk.ts'
import '../src/outbox/background.ts'
import { useOutboxRunner } from '../src/outbox/useOutbox.ts'

export default function RootLayout() {
  useKioskMode()
  useOutboxRunner()
  return (
    <GestureHandlerRootView style={{ flex: 1, backgroundColor: '#000' }}>
      <SafeAreaProvider>
        <StatusBar hidden style="light" />
        <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: '#000' }, animation: 'fade' }} />
      </SafeAreaProvider>
    </GestureHandlerRootView>
  )
}
