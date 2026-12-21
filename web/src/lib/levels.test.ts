import { describe, expect, it } from 'vitest'

import type { GameReport, PlayerRating } from '../types'
import { levelRows, modelName, ratingText } from './levels'

const rating = (r: Partial<PlayerRating>): PlayerRating => ({ rating: 800, pool: 'chesscom_rapid', model: 1060, source: 'request', level: 1100, ...r })

describe('ratingText', () => {
  it('names the rating as entered and its value on the model’s scale', () => {
    expect(ratingText(rating({}))).toBe('800 chess.com rapid as entered, about 1060 on Lichess blitz')
    expect(ratingText(rating({ pool: 'lichess_blitz', rating: 1500, model: 1500, level: 1500, source: 'pgn' }))).toBe(
      '1500 Lichess blitz from the game',
    )
  })

  it('says when the model cannot go that low or high', () => {
    expect(ratingText(rating({ rating: 400, model: 738, level: 1100 }))).toBe(
      '400 chess.com rapid as entered, about 738 on Lichess blitz, modelled at 1100, the lowest level the model knows',
    )
    expect(ratingText(rating({ rating: 2500, pool: 'lichess_blitz', model: 2500, level: 1900 }))).toBe(
      '2500 Lichess blitz as entered, modelled at 1900, the highest level the model knows',
    )
  })

  it('says when the rating was unknown', () => {
    expect(ratingText(rating({ rating: null, pool: null, model: 1500, source: 'default', level: 1500 }))).toBe('rating unknown, so 1500 is used')
  })
})

describe('levelRows', () => {
  const report = (extra: Partial<GameReport>) =>
    ({ white: { name: 'Alice' }, black: { name: 'Bob' }, ...extra }) as unknown as GameReport

  it('has a row per side when the report was tuned to the players', () => {
    const rows = levelRows(report({ ratings: { white: rating({}), black: rating({ rating: 850, model: 1100, source: 'pgn' }) }, human_model: 'maia3' }))
    expect(rows?.map(r => r.name)).toEqual(['Alice', 'Bob'])
    expect(rows?.[1].text).toBe('850 chess.com rapid from the game, about 1100 on Lichess blitz')
    expect(modelName(report({ human_model: 'maia3' }))).toBe('Maia-3')
  })

  it('is empty without ratings', () => {
    expect(levelRows(report({}))).toBeNull()
    expect(modelName(report({}))).toBe('')
  })
})
