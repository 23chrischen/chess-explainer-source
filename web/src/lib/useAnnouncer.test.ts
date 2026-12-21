import { Chess } from 'chessops/chess'
import { makeFen } from 'chessops/fen'
import { makeSan } from 'chessops/san'
import { parseUci } from 'chessops/util'
import { describe, expect, it } from 'vitest'

import type { MoveReport, MoveSkeleton } from '../types'
import { lineFromUcis, lineLabel, refAt } from './moveLinks'
import {
  ANNOUNCE_DELAY_MS,
  ANNOUNCE_FINISHED,
  announceExit,
  announceMove,
  announceOverview,
  announcePreview,
  announcePreviewStep,
} from './useAnnouncer'

// 1.e4 e5 2.Qh5 Nc6 3.Bc4 Nf6 4.Qxf7#
function game(): MoveSkeleton[] {
  const pos = Chess.default()
  return ['e2e4', 'e7e5', 'd1h5', 'b8c6', 'f1c4', 'g8f6', 'h5f7'].map((uci, i) => {
    const move = parseUci(uci)!
    const san = makeSan(pos, move)
    const fen_before = makeFen(pos.toSetup())
    pos.play(move)
    return { ply: i + 1, move_number: Math.ceil((i + 1) / 2), color: i % 2 ? 'black' : 'white', san, uci, ref: refAt(i + 1, san), fen_before, fen_after: makeFen(pos.toSetup()) }
  })
}
const sk = game()
const analysed = (ply: number, over: Partial<MoveReport>): MoveReport =>
  ({ ...sk[ply - 1], classification: 'blunder', label: 'Blunder', symbol: '??', short: 'Takes the pawn, but the knight is lost.', ...over }) as MoveReport

describe('the sentences (§11)', () => {
  it('announces a move with its symbol, class and short explanation', () => {
    const moves = [undefined, undefined, analysed(3, {})]
    expect(announceMove(sk, moves, 3)).toBe('2.Qh5??, Blunder: Takes the pawn, but the knight is lost.')
    expect(announceMove(sk, [analysed(1, { classification: 'best', symbol: '', short: 'Opens the centre.' })], 1)).toBe('1.e4, Best: Opens the centre.')
  })

  it('says a move is not analysed yet, and the overview at ply 0', () => {
    expect(announceMove(sk, [], 5)).toBe('3.Bc4, not analysed yet.')
    expect(announceMove(sk, [], 0)).toBe('Overview.')
    expect(announceMove(sk, [], 99)).toBe('Overview.')
  })

  it('announces the overview, and where it was opened over', () => {
    expect(announceOverview(sk, 0)).toBe('Overview.')
    expect(announceOverview(sk, 3)).toBe('Overview, opened over 2.Qh5.')
  })

  it('announces a preview that reached its target, and what Escape does', () => {
    const line = lineFromUcis(sk[4].fen_before, 5, ['f1c4', 'g8f6', 'c4f7'], 'reply', '2.Qh5', sk)
    const label = lineLabel(line, true)
    expect(announcePreview(label, line, 1)).toBe('Punished by, after 2.Qh5: 3.Bc4 Nf6. Escape returns to the game.')
    expect(announcePreview(label, line, 2)).toBe('Punished by, after 2.Qh5: 3.Bc4 Nf6 4.Bxf7+. Escape returns to the game.')
  })

  it('adds "Checkmate." for a mating line', () => {
    const line = lineFromUcis(sk[4].fen_before, 5, ['f1c4', 'g8f6', 'h5f7'], 'better', '3.Bc4', sk)
    expect(announcePreview(lineLabel(line, false), line, 2)).toBe(
      'Better line, instead of 3.Bc4: 3.Bc4 Nf6 4.Qxf7#. Escape returns to the game. Checkmate.',
    )
    expect(announcePreview(lineLabel(line, false), line, 1)).not.toContain('Checkmate')
  })

  it('announces each step of a preview, with checkmate', () => {
    const line = lineFromUcis(sk[4].fen_before, 5, ['f1c4', 'g8f6', 'h5f7'], 'line', '', sk)
    expect(announcePreviewStep(line, 0)).toBe('3.Bc4.')
    expect(announcePreviewStep(line, 1)).toBe('Nf6.')
    expect(announcePreviewStep(line, 2)).toBe('4.Qxf7#, checkmate.')
    expect(announcePreviewStep(line, -1)).toBe('Start of the line.')
    expect(announcePreviewStep(line, 9)).toBe('')
  })

  it('announces leaving a preview', () => {
    expect(announceExit(sk, 3)).toBe('Back to the game at 2.Qh5.')
    expect(announceExit(sk, 0)).toBe('Back to the game at the start.')
  })

  it('has the finish sentence and the 250 ms debounce', () => {
    expect(ANNOUNCE_FINISHED).toBe('Analysis finished.')
    expect(ANNOUNCE_DELAY_MS).toBe(250)
  })
})
