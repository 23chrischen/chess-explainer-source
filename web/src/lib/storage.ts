// Recently opened games and preferences, kept in this browser only. Every
// access is guarded: storage can be unavailable (private windows, blocked
// site data) or full.

import type { AdviceStyle, GameReport, Perspective } from '../types'
import { POOL_VALUES, type Pool } from './ratings'

const KEY = 'chess-explainer:recent:v1'
/** The most recently analysed games kept: enough to move between them without analysing any of them again. */
export const LIMIT = 5

export interface RecentGame {
  id: string
  savedAt: number
  report: GameReport
  perspective?: Perspective
  /** What was asked for (`analysisKey`), so asking for the same analysis again opens this copy instead. */
  key?: string
}

/** Can this browser keep anything? False in some private windows and when site data is blocked. */
export function storageAvailable(): boolean {
  try {
    const probe = 'chess-explainer:probe'
    localStorage.setItem(probe, '1')
    localStorage.removeItem(probe)
    return true
  } catch {
    return false
  }
}

/** A game as far as naming it goes: its headers and moves, from a report or read from a PGN here. */
type GameMoves = { headers: Record<string, string>; moves: { uci: string; fen_before?: string }[] }

export function gameId(report: GameMoves): string {
  const text = [report.headers.White, report.headers.Black, report.headers.Date, ...report.moves.map(m => m.uci)].join('|')
  let hash = 0
  for (let i = 0; i < text.length; i++) hash = (Math.imul(31, hash) + text.charCodeAt(i)) | 0
  return (hash >>> 0).toString(36)
}

type AnalyseRatings = { white?: { rating: number; pool: string }; black?: { rating: number; pool: string } }

/** Everything that changes what an analysis says: the game (as `gameId` names it, plus the players' ratings in the
 * PGN), the reader's side, the ratings they gave, and where it runs. Two requests with the same key get the same
 * report, so the second can open the first's saved copy. */
export function analysisKey(
  game: GameMoves,
  request: { perspective?: Perspective; ratings?: AnalyseRatings },
  mode: string,
): string {
  const rating = (side?: { rating: number; pool: string }) => (side ? `${side.rating}:${side.pool}` : '')
  return [
    mode,
    gameId(game),
    game.moves[0]?.fen_before ?? '',
    game.headers.WhiteElo ?? '',
    game.headers.BlackElo ?? '',
    request.perspective ?? '',
    rating(request.ratings?.white),
    rating(request.ratings?.black),
  ].join('|')
}

export function loadRecent(): RecentGame[] {
  try {
    const raw = localStorage.getItem(KEY)
    const list = raw ? (JSON.parse(raw) as RecentGame[]) : []
    return Array.isArray(list) ? list.filter(g => g && g.report && Array.isArray(g.report.moves)).slice(0, LIMIT) : []
  } catch {
    return []
  }
}

/** The saved copy of the analysis `key` names, if this browser has one. */
export function findAnalysis(key: string): RecentGame | undefined {
  return loadRecent().find(g => g.key === key && g.report.moves.length > 0)
}

/** Remember a game at the top of the list, dropping the oldest beyond `LIMIT`. Returns false when nothing could be
 * stored. */
export function saveRecent(report: GameReport, perspective: Perspective = null, key?: string): boolean {
  const id = gameId(report)
  const entry: RecentGame = { id, savedAt: Date.now(), report, perspective, ...(key ? { key } : {}) }
  let list = [entry, ...loadRecent().filter(g => g.id !== id)].slice(0, LIMIT)
  // Drop the oldest games until the list fits.
  while (list.length) {
    try {
      localStorage.setItem(KEY, JSON.stringify(list))
      return true
    } catch {
      list = list.slice(0, -1)
    }
  }
  return false
}

export function removeRecent(id: string): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(loadRecent().filter(g => g.id !== id)))
  } catch {
    // nothing to do
  }
}

export function clearRecent(): void {
  try {
    localStorage.removeItem(KEY)
  } catch {
    // nothing to do
  }
}

export function loadPreference<T extends string>(name: string, allowed: readonly T[], fallback: T): T {
  try {
    const value = localStorage.getItem(`chess-explainer:${name}`)
    return value && (allowed as readonly string[]).includes(value) ? (value as T) : fallback
  } catch {
    return fallback
  }
}

export function savePreference(name: string, value: string): void {
  try {
    localStorage.setItem(`chess-explainer:${name}`, value)
  } catch {
    // preferences are a convenience
  }
}

// --- the preferences the viewer has --------------------------------------------

const PERSPECTIVES = ['white', 'black', 'neutral'] as const
const ON_OFF = ['on', 'off'] as const

/** Point of view for the explanations; neutral (null) by default. */
export function loadPerspective(): Perspective {
  const value = loadPreference('perspective', PERSPECTIVES, 'neutral')
  return value === 'neutral' ? null : value
}

export function savePerspective(perspective: Perspective): void {
  savePreference('perspective', perspective ?? 'neutral')
}

/** Engine arrows on the board (default on). */
export function loadArrows(): boolean {
  return loadPreference('arrows', ON_OFF, 'on') === 'on'
}

export function saveArrows(on: boolean): void {
  savePreference('arrows', on ? 'on' : 'off')
}

/** Plan marks on the board: the arrows, circles and shaded squares of what the text says (default on). */
export function loadPlans(): boolean {
  return loadPreference('plans', ON_OFF, 'on') === 'on'
}

export function savePlans(on: boolean): void {
  savePreference('plans', on ? 'on' : 'off')
}

/** The written explanation of a move tried on the board (default off: the eval and engine lines show either way). */
export function loadExploreText(): boolean {
  return loadPreference('explore-text', ON_OFF, 'off') === 'on'
}

export function saveExploreText(on: boolean): void {
  savePreference('explore-text', on ? 'on' : 'off')
}

/** Single-key shortcuts (N, [, ], F, A, ?; default on, WCAG 2.1.4). */
export function loadShortcuts(): boolean {
  return loadPreference('shortcuts', ON_OFF, 'on') === 'on'
}

export function saveShortcuts(on: boolean): void {
  savePreference('shortcuts', on ? 'on' : 'off')
}

/** The reader's own rating and its pool, as last typed (used when the PGN doesn't say). */
export function loadRating(): { rating: number; pool: Pool } | null {
  try {
    const [rating, pool] = (localStorage.getItem('chess-explainer:rating') ?? '').split(' ')
    if (!/^\d+$/.test(rating ?? '') || !(POOL_VALUES as readonly string[]).includes(pool)) return null
    return { rating: Number(rating), pool: pool as Pool }
  } catch {
    return null
  }
}

export function saveRating(rating: number, pool: Pool): void {
  savePreference('rating', `${rating} ${pool}`)
}

const STYLES = ['easy', 'balanced', 'engine'] as const

/** How "Better was ..." moves are chosen (default: easy, shown as "Moves I’d find"). */
export function loadAdviceStyle(): AdviceStyle {
  return loadPreference('advice', STYLES, 'easy')
}

export function saveAdviceStyle(style: AdviceStyle): void {
  savePreference('advice', style)
}

const SITES = ['lichess', 'chesscom'] as const

/** The site the import box last looked a username up on (default Lichess). */
export function loadImportSite(): (typeof SITES)[number] {
  return loadPreference('import-site', SITES, 'lichess')
}

export function saveImportSite(site: (typeof SITES)[number]): void {
  savePreference('import-site', site)
}

/** The username the reader asked us to remember for imports, per site; only kept when they tick the box. */
export function loadImportUser(site: (typeof SITES)[number]): string {
  try {
    const name = localStorage.getItem(`chess-explainer:import-user:${site}`) ?? ''
    return /^[A-Za-z0-9_-]{2,30}$/.test(name) ? name : ''
  } catch {
    return ''
  }
}

/** Remember `name` for `site`, or forget it when `name` is ''. */
export function saveImportUser(site: (typeof SITES)[number], name: string): void {
  try {
    if (name) localStorage.setItem(`chess-explainer:import-user:${site}`, name)
    else localStorage.removeItem(`chess-explainer:import-user:${site}`)
  } catch {
    // a convenience
  }
}
