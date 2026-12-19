import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// photo-studio is a static app: frame detection runs in the browser
// (photo-core), so there is no backend to proxy to.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true,
    port: 7710,
  },
  test: { include: ['src/**/*.test.ts'] },
})
