// Which player levels the explanations were written for: one place on the page that names the ratings behind
// "players at your level", the conversion to the human model's scale, and the model.
import type { GameReport, PlayerRating } from '../types'
import { POOLS } from './ratings'

const MODEL_NAMES: Record<string, string> = { maia3: 'Maia-3', maia1: 'Maia-1' }
const SOURCES: Record<PlayerRating['source'], string> = { request: 'as entered', pgn: 'from the game', default: '' }

/** "800 chess.com rapid as entered, about 1060 on Lichess blitz (the human model's scale)". A band far from the
 * converted rating (Maia-1 starts at 1100) is named, since the explanations then speak about that band. */
export function ratingText(r: PlayerRating): string {
  if (r.rating === null || r.source === 'default') return `rating unknown, so ${r.level} is used`
  const pool = POOLS.find(p => p.value === r.pool)?.label ?? r.pool ?? ''
  const parts = [[String(r.rating), pool, SOURCES[r.source]].filter(Boolean).join(' ')]
  if (r.pool !== 'lichess_blitz' && r.pool !== 'other' && r.model !== r.rating) parts.push(`about ${r.model} on Lichess blitz`)
  if (r.model < r.level - 50) parts.push(`modelled at ${r.level}, the lowest level the model knows`)
  else if (r.model > r.level + 50) parts.push(`modelled at ${r.level}, the highest level the model knows`)
  return parts.join(', ')
}

/** "Maia-3", or "" when the report does not say. */
export function modelName(report: GameReport): string {
  return (report.human_model && MODEL_NAMES[report.human_model]) ?? ''
}
