import { defineConfig } from 'vitest/config'

// Vitest covers the pure logic only (src/**/*.test.ts); screens are checked on a device.
export default defineConfig({ test: { include: ['src/**/*.test.ts'] } })
