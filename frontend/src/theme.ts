import { useEffect, useState } from 'react'

export type ThemeChoice = 'auto' | 'light' | 'dark'

/** Bumps whenever the resolved colour scheme changes, so canvas charts can re-read CSS variables. */
export function useThemeVersion(): number {
  const [v, setV] = useState(0)
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const bump = () => setV((x) => x + 1)
    mq.addEventListener('change', bump)
    window.addEventListener('themechange', bump)
    return () => {
      mq.removeEventListener('change', bump)
      window.removeEventListener('themechange', bump)
    }
  }, [])
  return v
}

export function getThemeChoice(): ThemeChoice {
  const t = document.documentElement.dataset.theme
  return t === 'light' || t === 'dark' ? t : 'auto'
}

export function setThemeChoice(choice: ThemeChoice) {
  if (choice === 'auto') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = choice
  try {
    if (choice === 'auto') localStorage.removeItem('theme')
    else localStorage.setItem('theme', choice)
  } catch { /* private mode */ }
  window.dispatchEvent(new Event('themechange'))
}

export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

/** Categorical slot 1..8 in fixed order (never cycled). */
export function slotColor(slot: number): string {
  return cssVar(`--series-${Math.min(Math.max(slot, 1), 8)}`)
}

export function withAlpha(color: string, alpha: number): string {
  const m = /^#([0-9a-f]{6})$/i.exec(color)
  if (!m) return color
  const n = parseInt(m[1], 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`
}
