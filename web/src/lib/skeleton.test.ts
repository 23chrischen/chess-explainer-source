import { describe, expect, it } from 'vitest'

import { localSkeleton } from './skeleton'

describe('localSkeleton', () => {
  it('reads the moves with the fields the server would send', () => {
    const game = localSkeleton('[White "A"]\n[Black "B"]\n\n1. e4 e5 2. Nf3 *')!
    expect(game.headers).toMatchObject({ White: 'A', Black: 'B' })
    expect(game.moves.map(m => m.ref)).toEqual(['1.e4', '1...e5', '2.Nf3'])
    expect(game.moves[1]).toMatchObject({ ply: 2, move_number: 1, color: 'black', san: 'e5', uci: 'e7e5' })
    expect(game.moves[0].fen_before).toBe('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1')
    expect(game.moves[1].fen_before).toBe(game.moves[0].fen_after)
  })

  it('picks the numbered game from a multi-game paste', () => {
    const pgn = '[Event "one"]\n\n1. e4 *\n\n[Event "two"]\n\n1. d4 d5 *'
    expect(localSkeleton(pgn, 2)!.moves.map(m => m.ref)).toEqual(['1.d4', '1...d5'])
  })

  it('starts from a FEN header and numbers from it', () => {
    const fen = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'
    const game = localSkeleton(`[SetUp "1"]\n[FEN "${fen}"]\n\n1... c5 *`)!
    expect(game.moves[0]).toMatchObject({ ref: '1...c5', color: 'black', fen_before: fen })
  })

  it('gives up, leaving the verdict to the server, on a game it cannot read', () => {
    expect(localSkeleton('')).toBeNull()
    expect(localSkeleton('[White "A"]\n\n*')).toBeNull()
    expect(localSkeleton('1. e4 e4 *')).toBeNull() // illegal move
  })
})
