import { defineConfig } from 'vitest/config'

// Vitest covers the pure logic, and pins what the screens show and do against a stand-in
// for React Native (src/screens/); their layout is checked on a device.
export default defineConfig({ test: { include: ['src/**/*.test.ts'] } })
