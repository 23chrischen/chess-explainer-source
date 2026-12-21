// A player's rating on the human model's scale (Lichess blitz), from any pool.
// Mirrors chess_explainer/ratings.py; tests/data/rating_cases.json keeps the two in step.
// Anchors: ChessGoals' rating comparison (chess.com blitz is the hub), chess.com bullet from
// paul2t/chess-rating-converter, ECF through the ECF's own FIDE formula.

export const MIN_RATING = 600
export const MAX_RATING = 2600

export type Pool =
  | 'chesscom_rapid'
  | 'chesscom_blitz'
  | 'chesscom_bullet'
  | 'chesscom_daily'
  | 'lichess_rapid'
  | 'lichess_blitz'
  | 'lichess_bullet'
  | 'lichess_classical'
  | 'fide'
  | 'uscf'
  | 'ecf'
  | 'other'

export const POOLS: readonly { value: Pool; label: string }[] = [
  { value: 'chesscom_rapid', label: 'chess.com rapid' },
  { value: 'chesscom_blitz', label: 'chess.com blitz' },
  { value: 'chesscom_bullet', label: 'chess.com bullet' },
  { value: 'chesscom_daily', label: 'chess.com daily' },
  { value: 'lichess_rapid', label: 'Lichess rapid' },
  { value: 'lichess_blitz', label: 'Lichess blitz' },
  { value: 'lichess_bullet', label: 'Lichess bullet' },
  { value: 'lichess_classical', label: 'Lichess classical' },
  { value: 'fide', label: 'FIDE' },
  { value: 'uscf', label: 'USCF' },
  { value: 'ecf', label: 'ECF' },
  { value: 'other', label: 'Other' },
]

export const POOL_VALUES = POOLS.map(p => p.value)

const CC_BLITZ = [800, 1000, 1200, 1500, 1800, 2000, 2200]
const ANCHORS: Record<string, [number[], number[]]> = {
  lichess_blitz: [CC_BLITZ, [1290, 1425, 1555, 1755, 1950, 2080, 2210]],
  lichess_rapid: [CC_BLITZ, [1490, 1615, 1740, 1905, 2065, 2165, 2260]],
  lichess_bullet: [CC_BLITZ, [1240, 1375, 1515, 1735, 1970, 2135, 2300]],
  lichess_classical: [CC_BLITZ, [1610, 1690, 1770, 1900, 2035, 2120, 2205]],
  chesscom_rapid: [
    [800, 1200, 1500, 2000, 2200],
    [1085, 1420, 1655, 1995, 2110],
  ],
  uscf: [
    [800, 1200, 1500, 2000, 2200],
    [1150, 1415, 1600, 1890, 2010],
  ],
  fide: [
    [1200, 1500, 2000, 2200],
    [1670, 1740, 1965, 2075],
  ],
}

/** Piecewise-linear through the anchors, extended along the end segments. */
function interp(x: number, xs: number[], ys: number[]): number {
  let i = 1
  while (i < xs.length - 1 && x > xs[i]) i++
  const [x0, x1, y0, y1] = [xs[i - 1], xs[i], ys[i - 1], ys[i]]
  return y0 + ((x - x0) * (y1 - y0)) / (x1 - x0)
}

function toChesscomBlitz(rating: number, pool: Pool): number {
  if (pool === 'chesscom_blitz') return rating
  if (pool === 'chesscom_bullet') return (rating + 112.45) / 1.0365
  let key: string = pool === 'chesscom_daily' ? 'chesscom_rapid' : pool // no published comparison for daily
  if (pool === 'ecf') {
    rating = rating <= 1750 ? 0.6 * rating + 700 : rating
    key = 'fide'
  }
  const [xs, ys] = ANCHORS[key]
  // Below FIDE ~1670 there is no data (the 2024 raise squeezed ratings together): follow it point for point.
  if (key === 'fide' && rating < ys[0]) return xs[0] - (ys[0] - rating)
  return interp(rating, ys, xs)
}

/** Python's round(): halves go to the even neighbour, so both sides agree. */
function roundHalfEven(value: number): number {
  const floor = Math.floor(value)
  const diff = value - floor
  if (Math.abs(diff - 0.5) < 1e-9) return floor % 2 === 0 ? floor : floor + 1
  return Math.round(value)
}

/** `rating` in `pool` as a Lichess blitz rating (the human model's scale), clamped to 600-2600. */
export function modelRating(rating: number, pool: Pool): number {
  const value =
    pool === 'other' || pool === 'lichess_blitz' ? rating : interp(toChesscomBlitz(rating, pool), ...ANCHORS.lichess_blitz)
  return roundHalfEven(Math.min(MAX_RATING, Math.max(MIN_RATING, value)))
}

/** The other way: a Lichess blitz rating (the human model's scale) as a rating in `pool`, unclamped and unrounded.
 * Undoes `modelRating` before its clamp, through the same anchors. */
export function fromModelRating(model: number, pool: Pool): number {
  if (pool === 'other' || pool === 'lichess_blitz') return model
  const cc = interp(model, ANCHORS.lichess_blitz[1], ANCHORS.lichess_blitz[0])
  if (pool === 'chesscom_blitz') return cc
  if (pool === 'chesscom_bullet') return cc * 1.0365 - 112.45
  const key: string = pool === 'chesscom_daily' ? 'chesscom_rapid' : pool === 'ecf' ? 'fide' : pool
  const [xs, ys] = ANCHORS[key]
  const value = key === 'fide' && cc < xs[0] ? ys[0] - (xs[0] - cc) : interp(cc, xs, ys)
  if (pool === 'ecf') return value <= 1750 ? (value - 700) / 0.6 : value
  return value
}

function estimatedSeconds(timeControl: string): number | null {
  const m = /^\s*(\d+)(?:\+(\d+(?:\.\d+)?))?\s*$/.exec(timeControl)
  return m ? Number(m[1]) + 40 * Number(m[2] ?? 0) : null
}

/** The pool a game was played in, from its Site and TimeControl headers (chess.com and Lichess only). */
export function poolFromHeaders(headers: Record<string, string>): Pool | null {
  const site = `${headers.Site ?? ''} ${headers.Link ?? ''}`.toLowerCase()
  const tc = headers.TimeControl ?? ''
  const where = site.includes('lichess') ? 'lichess' : site.includes('chess.com') ? 'chesscom' : null
  if (!where) return null
  if (where === 'chesscom' && tc.includes('/')) return 'chesscom_daily'
  const seconds = estimatedSeconds(tc)
  if (seconds === null) return null
  if (where === 'lichess') {
    return seconds < 179 ? 'lichess_bullet' : seconds < 479 ? 'lichess_blitz' : seconds < 1499 ? 'lichess_rapid' : 'lichess_classical'
  }
  return seconds < 180 ? 'chesscom_bullet' : seconds < 600 ? 'chesscom_blitz' : 'chesscom_rapid'
}

/** A side's rating as the PGN gives it, with its pool, when both are known. */
export function ratingFromHeaders(headers: Record<string, string>, side: 'white' | 'black'): { rating: number; pool: Pool } | null {
  const pool = poolFromHeaders(headers)
  const elo = (headers[side === 'white' ? 'WhiteElo' : 'BlackElo'] ?? '').trim()
  if (!pool || !/^\d+$/.test(elo) || Number(elo) <= 0) return null
  return { rating: Number(elo), pool }
}
