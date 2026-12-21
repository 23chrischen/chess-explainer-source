import { describe, expect, it } from 'vitest'

import type { GameReport, Side } from '../types'
import { MIN_MOVES, displayPool, gameRating, ratingForLoss, ratingScales } from './performance'

function reportOf(acpl: number | null, headers: Record<string, string> = {}, moves = 30): GameReport {
  const list = Array.from({ length: moves * 2 }, (_, i) => ({ color: (i % 2 ? 'black' : 'white') as Side }))
  return {
    headers,
    moves: list,
    white: { acpl },
    black: { acpl },
  } as unknown as GameReport
}

describe('ratingForLoss', () => {
  it('goes down as the average loss goes up', () => {
    const values = Array.from({ length: 300 }, (_, i) => ratingForLoss(i).model)
    expect(values).toEqual([...values].sort((a, b) => b - a))
  })

  it('reads the fit and caps beyond 600-2600', () => {
    expect(ratingForLoss(35).model).toBeCloseTo(1738, 0)
    expect(ratingForLoss(80).model).toBeCloseTo(1315, 0)
    expect(ratingForLoss(0)).toEqual({ model: 2600, capped: 'high' })
    expect(ratingForLoss(400)).toEqual({ model: 600, capped: 'low' })
  })
})

describe('gameRating', () => {
  it("shows the game's own pool", () => {
    const lichess = gameRating(reportOf(80, { Site: 'https://lichess.org/abcd', TimeControl: '300+3' }), 'white')
    expect(lichess?.pool).toBe('lichess_blitz')
    expect(lichess?.display).toBe(String(Math.round(ratingForLoss(80).model / 50) * 50))
    expect(gameRating(reportOf(80, { Site: 'Chess.com', TimeControl: '600' }), 'black')?.pool).toBe('chesscom_rapid')
  })

  it('falls back to the pool the reader entered, then chess.com rapid', () => {
    const entered = { ...reportOf(80), ratings: { white: { source: 'request', pool: 'fide' }, black: { source: 'default', pool: null } } } as unknown as GameReport
    expect(displayPool(entered)).toBe('fide')
    expect(displayPool(reportOf(80))).toBe('chesscom_rapid')
  })

  it('is a multiple of 50, marked when capped', () => {
    expect(Number(gameRating(reportOf(37), 'white')?.display) % 50).toBe(0)
    expect(gameRating(reportOf(0), 'white')?.display).toMatch(/\+$/)
    expect(gameRating(reportOf(500), 'white')?.display).toMatch(/^</)
  })

  it('needs an average loss and enough moves', () => {
    expect(gameRating(reportOf(null), 'white')).toBeNull()
    expect(gameRating(reportOf(30, {}, MIN_MOVES - 1), 'white')).toBeNull()
    expect(gameRating(reportOf(30, {}, MIN_MOVES), 'white')).not.toBeNull()
  })
})

describe('ratingScales', () => {
  it('lists every scale, with the shown pool among them, and agrees with the shown number', () => {
    const rating = gameRating(reportOf(80, { Site: 'Chess.com', TimeControl: '180' }), 'white')!
    const rows = ratingScales(rating)
    expect(rows.map(r => r.label)).toContain('FIDE')
    expect(rows.find(r => r.pool === 'chesscom_blitz')?.display).toBe(rating.display)
    expect(rows.find(r => r.pool === 'lichess_blitz')?.display).toBe(String(Math.round(rating.model / 50) * 50))
  })
})
