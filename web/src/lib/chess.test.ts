import { describe, expect, it } from 'vitest'

import { capturedPieces, gameEnd, kingSquare, materialBalance, passTurn, replayLine, sideMaterial, turnOf } from './chess'

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

describe('capturedPieces', () => {
  it('is empty at the start', () => {
    expect(capturedPieces(START)).toEqual({ white: [], black: [] })
  })

  it('lists what each side has taken, most valuable first', () => {
    // White is missing a knight and a pawn; Black is missing the queen and two pawns.
    const fen = 'rnb1kbnr/ppp2ppp/8/8/8/8/PPPPPPP1/R1BQKBNR w KQkq - 0 1'
    expect(capturedPieces(fen)).toEqual({ white: ['q', 'p', 'p'], black: ['n', 'p'] })
  })

  it('does not count a promoted pawn as captured', () => {
    // White's h-pawn became a second queen (a3): White lost no material, so Black has captured nothing.
    expect(capturedPieces('rnbqkbnr/pppppppp/8/8/8/Q7/PPPPPPP1/RNBQKBNR w KQkq - 0 1')).toEqual({ white: [], black: [] })
  })

  it('still counts a real capture next to a promotion', () => {
    // As above, and White has also lost the g-pawn.
    expect(capturedPieces('rnbqkbnr/pppppppp/8/8/8/Q7/PPPPPP2/RNBQKBNR w KQkq - 0 1')).toEqual({ white: [], black: ['p'] })
  })
})

describe('materialBalance', () => {
  it('is zero at the start and counts pawns as 1 from White\'s side', () => {
    expect(materialBalance(START)).toBe(0)
    expect(materialBalance('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPP1/RNBQKBNR w KQkq - 0 1')).toBe(-1)
    expect(materialBalance('rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1')).toBe(9)
  })
})

describe('kingSquare', () => {
  it('finds each king', () => {
    expect(kingSquare(START, 'white')).toBe('e1')
    expect(kingSquare(START, 'black')).toBe('e8')
    expect(kingSquare('6k1/8/8/8/8/8/8/R3K3 b - - 0 1', 'black')).toBe('g8')
  })

  it('is undefined for a FEN without that king or one that does not parse', () => {
    expect(kingSquare('8/8/8/8/8/8/8/4K3 w - - 0 1', 'black')).toBeUndefined()
    expect(kingSquare('nonsense', 'white')).toBeUndefined()
  })
})

describe('gameEnd', () => {
  it('knows checkmate: the side to move is mated', () => {
    // Fool's mate.
    expect(gameEnd('rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3')).toBe('checkmate')
  })

  it('knows stalemate', () => {
    expect(gameEnd('7k/5Q2/6K1/8/8/8/8/8 b - - 0 1')).toBe('stalemate')
  })

  it('is undefined mid-game or for a bad FEN', () => {
    expect(gameEnd(START)).toBeUndefined()
    expect(gameEnd('x')).toBeUndefined()
  })
})

describe('line helpers', () => {
  it('replays a line, marking checkmate on its last step', () => {
    const steps = replayLine('rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2', ['d8h4'])
    expect(steps).toHaveLength(1)
    expect(steps[0]).toMatchObject({ san: 'Qh4#', check: true, end: 'checkmate', lastMove: ['d8', 'h4'] })
  })

  it('passes the turn and forfeits en passant', () => {
    expect(passTurn('rnbqkbnr/pppp1ppp/8/4pP2/8/8/PPPPP1PP/RNBQKBNR b KQkq e6 0 3')).toBe(
      'rnbqkbnr/pppp1ppp/8/4pP2/8/8/PPPPP1PP/RNBQKBNR w KQkq - 0 3',
    )
    expect(turnOf(START)).toBe('white')
    expect(turnOf(passTurn(START))).toBe('black')
  })
})

describe('sideMaterial', () => {
  it('shows the lead only on the side that is ahead', () => {
    const fen = 'rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1' // Black's queen is gone
    expect(sideMaterial(fen, 'white')).toEqual({ captured: ['q'], lead: 9 })
    expect(sideMaterial(fen, 'black')).toEqual({ captured: [], lead: 0 })
    expect(sideMaterial(START, 'white')).toEqual({ captured: [], lead: 0 })
  })
})
