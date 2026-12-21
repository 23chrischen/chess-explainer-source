import { describe, expect, it } from 'vitest'

import shared from '../../../tests/data/rating_cases.json'
import { MAX_RATING, MIN_RATING, POOL_VALUES, fromModelRating, modelRating, poolFromHeaders, ratingFromHeaders, type Pool } from './ratings'

describe('modelRating', () => {
  it('agrees with the Python conversion on every shared case', () => {
    for (const c of shared.cases) {
      expect(modelRating(c.rating, c.pool as Pool), `${c.pool} ${c.rating}`).toBe(c.model)
    }
  })

  it('is increasing and clamped in every pool', () => {
    for (const pool of POOL_VALUES) {
      const values = Array.from({ length: 31 }, (_, i) => modelRating(200 + 100 * i, pool))
      expect(values).toEqual([...values].sort((a, b) => a - b))
      expect(Math.min(...values)).toBeGreaterThanOrEqual(MIN_RATING)
      expect(Math.max(...values)).toBeLessThanOrEqual(MAX_RATING)
    }
  })
})

describe('reading the PGN', () => {
  it('finds the pool from the site and time control', () => {
    expect(poolFromHeaders({ Site: 'Chess.com', TimeControl: '600' })).toBe('chesscom_rapid')
    expect(poolFromHeaders({ Site: 'Chess.com', TimeControl: '180+2' })).toBe('chesscom_blitz')
    expect(poolFromHeaders({ Site: 'Chess.com', TimeControl: '1/86400' })).toBe('chesscom_daily')
    expect(poolFromHeaders({ Site: 'https://lichess.org/abcd', TimeControl: '600+5' })).toBe('lichess_rapid')
    expect(poolFromHeaders({ Site: 'https://lichess.org/abcd', TimeControl: '300+3' })).toBe('lichess_blitz')
    expect(poolFromHeaders({ Site: 'London ENG', TimeControl: '5400' })).toBeNull()
  })

  it("reads a side's rating only when the pool is known", () => {
    const headers = { Site: 'Chess.com', TimeControl: '600', WhiteElo: '1450', BlackElo: '?' }
    expect(ratingFromHeaders(headers, 'white')).toEqual({ rating: 1450, pool: 'chesscom_rapid' })
    expect(ratingFromHeaders(headers, 'black')).toBeNull()
    expect(ratingFromHeaders({ WhiteElo: '1450' }, 'white')).toBeNull()
  })
})

describe('fromModelRating', () => {
  it('undoes modelRating in every pool', () => {
    for (const pool of POOL_VALUES) {
      for (let model = 700; model <= 2500; model += 50) {
        expect(modelRating(fromModelRating(model, pool), pool), `${pool} ${model}`).toBeCloseTo(model, -1)
      }
    }
  })

  it('reads the anchors back', () => {
    expect(fromModelRating(1555, 'chesscom_blitz')).toBeCloseTo(1200)
    expect(fromModelRating(1555, 'lichess_rapid')).toBeCloseTo(1740)
    expect(fromModelRating(1755, 'chesscom_rapid')).toBeCloseTo(1655)
  })
})
