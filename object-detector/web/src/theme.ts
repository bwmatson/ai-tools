// Dark unless light was chosen. index.html starts dark, so a dark page never
// flashes light while loading.
export type Theme = 'dark' | 'light'

const key = 'theme'

export const themeFrom = (stored: string | null): Theme => (stored === 'light' ? 'light' : 'dark')

export const storedTheme = (): Theme => themeFrom(localStorage.getItem(key))

export function applyTheme(theme: Theme) {
  document.documentElement.classList.toggle('dark', theme === 'dark')
  localStorage.setItem(key, theme)
}
