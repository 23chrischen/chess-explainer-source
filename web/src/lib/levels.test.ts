import { describe, expect, it } from 'vitest'

import type { GameReport, PlayerRating } from '../types'
import { modelName, ratingText } from './levels'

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

describe('modelName', () => {
  const report = (extra: Partial<GameReport>) => ({ ...extra }) as unknown as GameReport

  it('names the human model, or nothing when the report does not say', () => {
    expect(modelName(report({ human_model: 'maia3' }))).toBe('Maia-3')
    expect(modelName(report({}))).toBe('')
  })
})
