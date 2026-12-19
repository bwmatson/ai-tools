import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config'

// `npm run generate-icons` renders public/icon.svg into the PNG icons the
// manifest lists (64/192/512, maskable, apple-touch). The PNGs are committed.
export default defineConfig({
  preset: {
    ...minimal2023Preset,
    maskable: { ...minimal2023Preset.maskable, resizeOptions: { background: '#f3f3f0' } },
    apple: { ...minimal2023Preset.apple, resizeOptions: { background: '#f3f3f0' } },
  },
  images: ['public/icon.svg'],
})
