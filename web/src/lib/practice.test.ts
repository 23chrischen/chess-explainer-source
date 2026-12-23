import { describe, expect, it } from 'vitest'

import type { MoveReport } from '../types'
import { attemptOf, checked, nextPuzzle, puzzlesOf, scoreLine, showAnswer, startPractice, tryMove, uncheckable, whoseMistakes } from './practice'

// After 1.e4 e5 2.Nf3: Black's 2...f6 is the "mistake"; 2...Nc6 the best move, 2...d6 an option nearly as good.
const FEN = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2'

const option = (uci: string, value: number) => ({ uci, ref: uci, value, engine: false, p: {}, steps: [], line_uci: [], line: '', text: '', simpler: '' })

const move = (extra: Partial<MoveReport> = {}) =>
  ({
    ply: 4,
    move_number: 2,
    color: 'black',
    san: 'f6',
    uci: 'f7f6',
    ref: '2...f6',
    symbol: '?',
    fen_before: FEN,
    classification: 'mistake',
    label: 'Mistake',
    best_line_uci: ['b8c6', 'f1c4'],
    better: { played_value: 0.3, level: 1500, style: 'easy', text: '', options: [option('b8c6', 0.5), option('d7d6', 0.48), option('a7a6', 0.4)], engine_hard: '', hard: '' },
    ...extra,
  }) as MoveReport

describe('puzzlesOf', () => {
  it('makes a puzzle of each mistake by the reader’s side', () => {
    const [p] = puzzlesOf([undefined, move(), move({ color: 'white' }), move({ classification: 'inaccuracy' })], 'black')
    expect(p.played).toBe('2...f6?')
    expect(p.best).toEqual({ uci: 'b8c6', ref: '2...Nc6' })
    expect(p.answers).toEqual(['b8c6', 'd7d6'])
    expect(puzzlesOf([move(), move({ color: 'white' })], null)).toHaveLength(2)
  })

  it('skips moves without a better move', () => {
    expect(puzzlesOf([move({ best_line_uci: [] })], 'black')).toEqual([])
  })
})

describe('a practice run', () => {
  const start = () => startPractice(puzzlesOf([move(), move({ ply: 6 })], 'black'))!
  const at = (s: ReturnType<typeof start>, uci: string) => attemptOf(s.puzzles[s.at], uci)!

  it('solves a known answer at once', () => {
    const s = tryMove(start(), at(start(), 'd7d6'))
    expect(s.status).toEqual({ kind: 'solved', tried: { uci: 'd7d6', ref: '2...d6' }, best: false })
    expect(s.results).toEqual(['first'])
  })

  it('rejects the game move and asks the explainer about others', () => {
    let s = tryMove(start(), at(start(), 'f7f6'))
    expect(s.status).toEqual({ kind: 'trying', note: { kind: 'game', ref: '2...f6' } })
    s = tryMove(s, at(s, 'a7a6'))
    expect(s.status.kind).toBe('checking')
    s = checked(s, { classification: 'inaccuracy', label: 'Inaccuracy' })
    expect(s.status).toEqual({ kind: 'trying', note: { kind: 'worse', ref: '2...a6', sentence: 'is an inaccuracy' } })
    s = checked(tryMove(s, at(s, 'g8f6')), { classification: 'excellent', label: 'Excellent' })
    expect(s.status).toMatchObject({ kind: 'solved', best: false })
    expect(s.results).toEqual(['found'])
  })

  it('does not count a move the explainer could not judge', () => {
    const s = uncheckable(tryMove(start(), at(start(), 'a7a6')))
    expect(s.status).toEqual({ kind: 'trying' })
    expect(s.wrong).toBe(0)
  })

  it('moves on and ends with the score', () => {
    let s = showAnswer(start())
    s = nextPuzzle(s)
    expect(s.at).toBe(1)
    s = nextPuzzle(tryMove(s, at(s, 'b8c6')))
    expect(s.done).toBe(true)
    expect(scoreLine(s.results)).toBe('You found a better move in 1 of 2 positions on the first try.')
  })
})

describe('scoreLine', () => {
  it('reads naturally', () => {
    expect(scoreLine(['shown'])).toBe('You found a better move in 0 of 1 position.')
    expect(scoreLine(['found', 'shown'])).toBe('You found a better move in 1 of 2 positions.')
    expect(scoreLine(['first', 'first'])).toBe('You found a better move in 2 of 2 positions, all on the first try.')
    expect(scoreLine(['first', 'found', 'shown'])).toBe('You found a better move in 2 of 3 positions, 1 on the first try.')
  })
})

describe('whoseMistakes', () => {
  it('names the side', () => {
    const [b] = puzzlesOf([move()], null)
    expect(whoseMistakes([b], 'black')).toBe('your')
    expect(whoseMistakes([b], null)).toBe('Black’s')
    expect(whoseMistakes([b, { ...b, color: 'white' }], null)).toBe('the')
  })
})
