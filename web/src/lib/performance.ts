// A game rating per player, like chess.com's: the rating of a player who would usually play a game like this one.
// Fitted on 199 rated Lichess blitz and rapid games (398 players, 600-2700, Stockfish depth 12): the rating goes down
// with the log of the average centipawn loss. One game says little: the fit was within 350 points of the player's
// real rating half the time (guessing the average rating: 480), and accuracy alone did worse than the loss.
// It lives on the Lichess blitz scale (the human model's) and is shown in the game's own pool through ratings.ts.
import type { GameReport, Side } from '../types'
import { MAX_RATING, MIN_RATING, POOLS, fromModelRating, poolFromHeaders, type Pool } from './ratings'

/** Lichess blitz rating = INTERCEPT - SLOPE * ln(average loss + 5). */
export const INTERCEPT = 3809
export const SLOPE = 561.4

/** Fewer moves than this per player and the average loss says too little to rate. */
export const MIN_MOVES = 10

/** The scales the tooltip lists, in this order. */
const SCALES: readonly Pool[] = [
  'chesscom_rapid',
  'chesscom_blitz',
  'chesscom_bullet',
  'lichess_classical',
  'lichess_rapid',
  'lichess_blitz',
  'lichess_bullet',
  'fide',
  'uscf',
]

export interface GameRating {
  /** On the Lichess blitz scale, clamped to 600-2600. */
  model: number
  /** Beyond 600-2600 on Lichess blitz: shown as "<600" or "2600+". */
  capped: 'low' | 'high' | null
  /** The pool it is shown in. */
  pool: Pool
  /** "1550": rounded to 50 like chess.com's. */
  display: string
}

/** The rating that goes with an average centipawn loss, clamped to the converter's range. */
export function ratingForLoss(acpl: number): { model: number; capped: GameRating['capped'] } {
  const value = INTERCEPT - SLOPE * Math.log(Math.max(0, acpl) + 5)
  if (value > MAX_RATING) return { model: MAX_RATING, capped: 'high' }
  if (value < MIN_RATING) return { model: MIN_RATING, capped: 'low' }
  return { model: value, capped: null }
}

function round50(value: number): number {
  return Math.round(value / 50) * 50
}

function show(model: number, capped: GameRating['capped'], pool: Pool): string {
  const value = String(round50(fromModelRating(model, pool)))
  return capped === 'high' ? `${value}+` : capped === 'low' ? `<${value}` : value
}

/** The pool to show ratings in: the game's own (from its site and time control), else the one a reader entered
 * their rating in, else chess.com rapid. */
export function displayPool(report: GameReport): Pool {
  const fromGame = poolFromHeaders(report.headers)
  if (fromGame) return fromGame
  const entered = [report.ratings?.white, report.ratings?.black].find(r => r?.source === 'request' && r.pool)?.pool
  const known = POOLS.find(p => p.value === entered && p.value !== 'other')
  return known ? known.value : 'chesscom_rapid'
}

/** One side's game rating, or null when it has no average loss or too few moves to judge. */
export function gameRating(report: GameReport, side: Side): GameRating | null {
  const acpl = report[side].acpl
  const moves = report.moves.filter(m => m.color === side).length
  if (acpl === null || acpl === undefined || moves < MIN_MOVES) return null
  const { model, capped } = ratingForLoss(acpl)
  const pool = displayPool(report)
  return { model, capped, pool, display: show(model, capped, pool) }
}

/** The same game rating on every scale the tooltip lists. */
export function ratingScales(rating: GameRating): { pool: Pool; label: string; display: string }[] {
  return SCALES.map(pool => ({ pool, label: POOLS.find(p => p.value === pool)?.label ?? pool, display: show(rating.model, rating.capped, pool) }))
}
