// How each move classification looks: the one table that drives the board
// badge, move list, graph markers, class band and legend (spec §3). Colours
// come only from design.md's palette; fg is chosen for contrast against bg.

import type { Classification } from '../types'

export type ClassIcon = 'star' | 'check' | 'book' | 'only' | 'cross'

export interface ClassStyle {
  label: string
  sentence: string // "is a blunder", used in headings
  glyph: string // '!!' | '!' | '?!' | '?' | '??' | '' (an icon is drawn instead)
  icon?: ClassIcon
  bg: string
  fg: string
  ring?: { color: string; width: number } // good: success border 1.5 · miss: coral 2
  /** Class band in the explanation card: brilliant/great/inaccuracy/mistake/blunder fill, miss hollow, the rest quiet. */
  band: 'fill' | 'hollow' | 'quiet'
}

export const ORDER: Classification[] = [
  'brilliant',
  'great',
  'best',
  'excellent',
  'good',
  'book',
  'forced',
  'inaccuracy',
  'mistake',
  'miss',
  'blunder',
]

export const CLASSES: Record<Classification, ClassStyle> = {
  brilliant: { label: 'Brilliant', sentence: 'is brilliant', glyph: '!!', bg: '#a8d8c4', fg: '#0a2e0e', band: 'fill' },
  great: { label: 'Great move', sentence: 'is a great move', glyph: '!', bg: '#254fad', fg: '#ffffff', band: 'fill' },
  best: { label: 'Best', sentence: 'is the best move', glyph: '', icon: 'star', bg: '#006400', fg: '#ffffff', band: 'quiet' },
  excellent: { label: 'Excellent', sentence: 'is excellent', glyph: '', icon: 'check', bg: '#39bf45', fg: '#181d26', band: 'quiet' },
  good: {
    label: 'Good',
    sentence: 'is good',
    glyph: '',
    icon: 'check',
    bg: '#ffffff',
    fg: '#006400',
    ring: { color: '#39bf45', width: 1.5 },
    band: 'quiet',
  },
  book: { label: 'Book', sentence: 'is a book move', glyph: '', icon: 'book', bg: '#f5e9d4', fg: '#181d26', band: 'quiet' },
  forced: { label: 'Forced', sentence: 'is forced', glyph: '', icon: 'only', bg: '#e0e2e6', fg: '#181d26', band: 'quiet' },
  inaccuracy: { label: 'Inaccuracy', sentence: 'is an inaccuracy', glyph: '?!', bg: '#f4d35e', fg: '#181d26', band: 'fill' },
  mistake: { label: 'Mistake', sentence: 'is a mistake', glyph: '?', bg: '#fcab79', fg: '#181d26', band: 'fill' },
  miss: {
    label: 'Miss',
    sentence: 'is a miss',
    glyph: '',
    icon: 'cross',
    bg: '#ffffff',
    fg: '#aa2d00',
    ring: { color: '#aa2d00', width: 2 },
    band: 'hollow',
  },
  blunder: { label: 'Blunder', sentence: 'is a blunder', glyph: '??', bg: '#aa2d00', fg: '#ffffff', band: 'fill' },
}

/** The mate disc (board only, §3.3): ink with a white `#`. */
export const MATE_STYLE = { glyph: '#', bg: '#181d26', fg: '#ffffff' } as const

/** Icon markup on a 24-unit grid centred on 12,12 (§3.2). `fg` is the glyph colour, `currentColor` inside HTML badges. */
export const ICON_PATHS: Record<ClassIcon, (fg: string) => string> = {
  star: fg => `<path d="M12 3.2l2.66 5.62 6.16.78-4.52 4.27 1.16 6.1L12 16.98l-5.46 2.99 1.16-6.1L3.18 9.6l6.16-.78z" fill="${fg}"/>`,
  check: fg =>
    `<path d="M5.5 12.6l4.2 4.2 8.8-9.6" fill="none" stroke="${fg}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>`,
  book: fg =>
    `<path d="M3.5 6.2c3-.9 5.8-.5 8.5 1.3v11.2c-2.7-1.7-5.5-2.2-8.5-1.3zM20.5 6.2c-3-.9-5.8-.5-8.5 1.3v11.2c2.7-1.7 5.5-2.2 8.5-1.3z" fill="${fg}"/>`,
  only: fg => `<rect x="6.5" y="6.5" width="11" height="11" rx="1" fill="none" stroke="${fg}" stroke-width="2.6"/>`,
  cross: fg => `<path d="M7.5 7.5l9 9M16.5 7.5l-9 9" fill="none" stroke="${fg}" stroke-width="3" stroke-linecap="round"/>`,
}

const NOTABLE = new Set<Classification>(['brilliant', 'great', 'inaccuracy', 'mistake', 'miss', 'blunder'])
const ERRORS = new Set<Classification>(['inaccuracy', 'mistake', 'miss', 'blunder'])

/** Gets a badge in the move list and rail, a graph marker and a class-coloured band. */
export function isNotable(c: Classification): boolean {
  return NOTABLE.has(c)
}

/** Drives "Punished by", the coral arrow, N / Shift+N and "Next mistake". */
export function isError(c: Classification): boolean {
  return ERRORS.has(c)
}

/** Best, excellent, good, book and forced: a hairline kicker instead of a coloured band. */
export function isQuiet(c: Classification | string): boolean {
  return classStyle(c).band === 'quiet'
}

/** Style for a class string from a report. An unknown class (a newer report) falls back to
 * `good`'s look and uses the report's own `label` when given. */
export function classStyle(c: Classification | string, label?: string): ClassStyle {
  const known = (CLASSES as Record<string, ClassStyle | undefined>)[c]
  if (known) return known
  return { ...CLASSES.good, label: label || c }
}
