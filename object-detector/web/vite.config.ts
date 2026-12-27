import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Development only: the built app is served by the Python backend.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 7731,
    proxy: { '/api': 'http://localhost:7730' },
  },
  test: { include: ['src/**/*.test.ts'] },
})
