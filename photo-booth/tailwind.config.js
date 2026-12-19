/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./app/**/*.{ts,tsx}', './src/**/*.{ts,tsx}'],
  presets: [require('nativewind/preset')],
  theme: {
    extend: {
      // Black reads as mirror behind the booth's glass; only what's lit shows.
      // The accent is photo-studio's blue.
      colors: {
        mirror: '#000000',
        panel: '#0f1115',
        line: '#2a2f3a',
        ink: '#f5f6f8',
        muted: '#9aa3b2',
        accent: '#3b82f6',
        warn: '#f59e0b',
      },
    },
  },
}
