import { useState } from 'react'
import { applyTheme, storedTheme } from '../theme.ts'

export function ThemeToggle({ className = '' }: { className?: string }) {
  const [theme, setTheme] = useState(storedTheme)
  const other = theme === 'dark' ? 'light' : 'dark'
  return (
    <button
      className={`rounded border border-stone-300 bg-white px-2 py-1 text-sm hover:bg-stone-50 dark:border-stone-600 dark:bg-stone-800 dark:hover:bg-stone-700 ${className}`}
      onClick={() => {
        applyTheme(other)
        setTheme(other)
      }}
    >
      {other === 'light' ? '☀ Light' : '☾ Dark'}
    </button>
  )
}
