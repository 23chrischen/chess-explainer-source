// Layout mode from the viewport (spec §6.1). All sizing is in CSS; this only
// tells components which structure to render.

import { useMemo, useSyncExternalStore } from 'react'

export type LayoutMode = 'wide' | 'desktop' | 'tablet' | 'mobile'

export interface Layout {
  mode: LayoutMode
  /** Tablet and mobile: the page scrolls and a bottom bar replaces the controls row. */
  touchLayout: boolean
  /** The primary pointer is coarse (a finger): hide key hints. */
  coarse: boolean
  reducedMotion: boolean
}

export const BREAKPOINTS = { wide: 1344, desktop: 1024, tablet: 768 } as const

const QUERIES = {
  wide: `(min-width: ${BREAKPOINTS.wide}px)`,
  desktop: `(min-width: ${BREAKPOINTS.desktop}px)`,
  tablet: `(min-width: ${BREAKPOINTS.tablet}px)`,
  coarse: '(pointer: coarse)',
  reducedMotion: '(prefers-reduced-motion: reduce)',
} as const

export function layoutModeFor(width: number): LayoutMode {
  if (width >= BREAKPOINTS.wide) return 'wide'
  if (width >= BREAKPOINTS.desktop) return 'desktop'
  if (width >= BREAKPOINTS.tablet) return 'tablet'
  return 'mobile'
}

function matches(query: string): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia(query).matches
}

/** `prefers-reduced-motion: reduce`, read when called (safe without a window). */
export function prefersReducedMotion(): boolean {
  return matches(QUERIES.reducedMotion)
}

/** The state as a string so useSyncExternalStore can compare snapshots: "wide|0|0". */
function readSnapshot(): string {
  const mode: LayoutMode = matches(QUERIES.wide)
    ? 'wide'
    : matches(QUERIES.desktop)
      ? 'desktop'
      : matches(QUERIES.tablet)
        ? 'tablet'
        : 'mobile'
  return `${mode}|${matches(QUERIES.coarse) ? 1 : 0}|${matches(QUERIES.reducedMotion) ? 1 : 0}`
}

const SERVER_SNAPSHOT = 'desktop|0|0'

function subscribe(onChange: () => void): () => void {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return () => {}
  const lists = Object.values(QUERIES).map(q => window.matchMedia(q))
  lists.forEach(list => list.addEventListener('change', onChange))
  return () => lists.forEach(list => list.removeEventListener('change', onChange))
}

export function parseLayout(snapshot: string): Layout {
  const [mode, coarse, reduced] = snapshot.split('|')
  return {
    mode: mode as LayoutMode,
    touchLayout: mode === 'tablet' || mode === 'mobile',
    coarse: coarse === '1',
    reducedMotion: reduced === '1',
  }
}

export function useLayout(): Layout {
  const snapshot = useSyncExternalStore(subscribe, readSnapshot, () => SERVER_SNAPSHOT)
  return useMemo(() => parseLayout(snapshot), [snapshot])
}
