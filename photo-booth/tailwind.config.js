/** @type {import('tailwindcss').Config} */
module.exports = {
  // Tests and their stand-in for React Native ship nothing, so their words make no rules.
  content: ['./app/**/*.{ts,tsx}', './src/**/*.{ts,tsx}', '!./src/**/*.test.ts', '!./src/screens/rnTest.ts'],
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
