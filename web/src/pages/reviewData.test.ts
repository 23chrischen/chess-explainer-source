import { describe, expect, it } from 'vitest'

import { connectingState, gameReducer, type GameState } from '../lib/game'
import type { BoardView } from '../lib/useReview'
import type { GameReport, MoveReport, MoveSkeleton, StreamEvent } from '../types'
import { anchorIsError, evalFor, pendingInfo, platesFor, progressStatus } from './reviewData'

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

function skeleton(count: number): MoveSkeleton[] {
  return Array.from({ length: count }, (_, i) => ({
    ply: i + 1,
    move_number: Math.ceil((i + 1) / 2),
    color: i % 2 ? 'black' : 'white',
    san: 'Nf3',
    uci: 'g1f3',
    ref: `${Math.ceil((i + 1) / 2)}${i % 2 ? '...' : '.'}Nf3`,
    fen_before: START,
    fen_after: START,
  }))
}

function analysed(skel: MoveSkeleton, classification: MoveReport['classification'] = 'best'): MoveReport {
  return { ...skel, classification, label: classification, symbol: '', win_percent_after: 60, eval_after: '+0.40', eval_before: '+0.20', eval_after_cp: 40, eval_after_mate: null } as unknown as MoveReport
}

/** A live game with `count` moves, `done` of them analysed, in the given status. */
function live(count: number, done: number, status: 'connecting' | 'queued' | 'analysing' | 'cancelled' | 'error' = 'analysing'): GameState {
  const skel = skeleton(count)
  let state = gameReducer(null, { type: 'connect', request: { pgn: 'x' }, now: 0 })!
  state = gameReducer(state, { type: 'event', now: 0, event: { type: 'start', headers: {}, total: count, engine: 'SF', settings: '', moves: skel } as StreamEvent })!
  for (let i = 0; i < done; i++) state = gameReducer(state, { type: 'event', now: 100 * (i + 1), event: { type: 'move', move: analysed(skel[i]) } })!
  if (status === 'connecting') state = { ...state, status: 'connecting' }
  if (status === 'queued') state = gameReducer(state, { type: 'event', now: 0, event: { type: 'queued' } })!
  if (status === 'cancelled') state = gameReducer(state, { type: 'cancel', now: 1000 })!
  if (status === 'error') state = gameReducer(state, { type: 'fail', message: 'boom', now: 1000 })!
  return state
}

describe('pendingInfo', () => {
  it('has nothing to say at the start position or for an analysed move', () => {
    const game = live(10, 4)
    expect(pendingInfo(game, 0)).toBeNull()
    expect(pendingInfo(game, 3)).toBeNull()
  })

  it('names the move Stockfish is on, and the ones waiting behind it', () => {
    const game = live(10, 4)
    expect(pendingInfo(game, 5)).toEqual({ state: 'analysing', frontierRef: game.skeleton[4].ref })
    const waiting = pendingInfo(game, 8)
    expect(waiting).toMatchObject({ state: 'waiting', frontierRef: game.skeleton[4].ref })
    expect(waiting?.etaMs).toBeGreaterThan(0) // four moves in: enough to estimate
  })

  it('says queued while the analysis has not started', () => {
    expect(pendingInfo(live(10, 0, 'queued'), 1)).toEqual({ state: 'queued' })
    expect(pendingInfo(connectingState(0), 1)).toEqual({ state: 'queued' })
  })

  it('says where a cancelled or failed analysis stopped', () => {
    const cancelled = pendingInfo(live(10, 4, 'cancelled'), 6)
    expect(cancelled).toMatchObject({ state: 'stopped', cause: 'cancelled', stoppedAt: { n: 3, N: 5 } })
    expect(pendingInfo(live(10, 4, 'error'), 6)).toMatchObject({ state: 'stopped', cause: 'error' })
  })
})

describe('progressStatus', () => {
  it('shows progress only for an analysis that has not finished', () => {
    expect(progressStatus(live(10, 4))).toBe('analysing')
    expect(progressStatus(live(10, 0, 'queued'))).toBe('queued')
    expect(progressStatus(live(10, 0, 'connecting'))).toBe('connecting')
    expect(progressStatus(live(10, 4, 'cancelled'))).toBe('cancelled')
    expect(progressStatus(live(10, 4, 'error'))).toBe('error')
  })

  it('shows none for a finished game or one that was opened', () => {
    const game = { ...live(10, 10), status: 'done' } as GameState
    expect(progressStatus(game)).toBeNull()
    expect(progressStatus({ ...live(10, 4), origin: 'sample' } as GameState)).toBeNull()
  })
})

describe('platesFor', () => {
  const view = (extra: Partial<BoardView> = {}): BoardView => ({ fen: START, check: false, turnColor: 'white', ...extra })
  const report = { white: { accuracy: 74.3 }, black: { accuracy: 89.2 } } as unknown as GameReport

  it('puts the side at the top of the board on the top plate', () => {
    const white = platesFor({ headers: { White: 'Ann', Black: 'Bob' }, report: null, view: view(), orientation: 'white' })
    expect(white.top).toMatchObject({ side: 'black', name: 'Bob', toMove: false })
    expect(white.bottom).toMatchObject({ side: 'white', name: 'Ann', toMove: true })
    const flipped = platesFor({ headers: {}, report: null, view: view(), orientation: 'black' })
    expect(flipped.top.side).toBe('white')
    expect(flipped.bottom.side).toBe('black')
  })

  it('reads accuracy from the report, and waits for it while the analysis runs', () => {
    expect(platesFor({ headers: {}, report, view: view(), orientation: 'white' }).bottom).toMatchObject({ accuracy: 74.3, pending: false })
    expect(platesFor({ headers: {}, report: null, view: view(), orientation: 'white' }).bottom).toMatchObject({ accuracy: null, pending: true })
  })

  it('marks the checkmated side instead of the side to move', () => {
    const plates = platesFor({ headers: {}, report, view: view({ turnColor: 'black', end: 'checkmate' }), orientation: 'white' })
    expect(plates.top).toMatchObject({ side: 'black', mated: true, toMove: false })
    expect(plates.bottom).toMatchObject({ mated: false, toMove: false })
  })
})

describe('evalFor', () => {
  const moves = [analysed(skeleton(2)[0]), analysed(skeleton(2)[1])]
  const view: BoardView = { fen: START, check: false, turnColor: 'white' }

  it('is neutral for a move that is not analysed yet', () => {
    expect(evalFor([undefined, undefined], 1, view, false).whitePercent).toBeNull()
  })

  it('carries the exact evaluation for the accessible name', () => {
    expect(evalFor(moves, 2, view, false)).toMatchObject({ whitePercent: 60, evalText: '+0.40' })
  })

  it('is neutral in a preview, except on a checkmate step', () => {
    expect(evalFor(moves, 2, view, true).whitePercent).toBeNull()
    expect(evalFor(moves, 2, { ...view, turnColor: 'black', end: 'checkmate' }, true)).toMatchObject({ whitePercent: 100, label: '#', evalText: '#' })
  })
})

describe('anchorIsError', () => {
  const skel = skeleton(4)
  const moves = [analysed(skel[0]), analysed(skel[1], 'blunder'), undefined, undefined]

  it('looks the anchor move up by its reference', () => {
    expect(anchorIsError(skel, moves, skel[1].ref)).toBe(true)
    expect(anchorIsError(skel, moves, skel[0].ref)).toBe(false)
  })

  it('is false for no anchor, an unknown one and a move not analysed yet', () => {
    expect(anchorIsError(skel, moves, '')).toBe(false)
    expect(anchorIsError(skel, moves, '99.e4')).toBe(false)
    expect(anchorIsError(skel, moves, skel[2].ref)).toBe(false)
  })
})
