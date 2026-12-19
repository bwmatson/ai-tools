import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'

// photo-studio is a static app: frame detection runs in the browser
// (photo-core), so there is no backend to proxy to.
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    // Installable and offline: the whole app is static, so precaching the
    // build is enough. A new build is picked up on the next launch.
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'apple-touch-icon-180x180.png'],
      manifest: {
        name: 'Photo Studio',
        short_name: 'Photo Studio',
        description: 'Fill a design template with photos.',
        theme_color: '#f3f3f0',
        background_color: '#f3f3f0',
        display: 'standalone',
        start_url: '/',
        icons: [
          { src: 'pwa-64x64.png', sizes: '64x64', type: 'image/png' },
          { src: 'pwa-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa-512x512.png', sizes: '512x512', type: 'image/png' },
          { src: 'maskable-icon-512x512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
    }),
  ],
  server: {
    host: true,
    port: 7710,
  },
  test: { include: ['src/**/*.test.ts'] },
})
