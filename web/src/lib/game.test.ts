import { describe, expect, it } from 'vitest'

import type { GameReport, MoveReport, MoveSkeleton, StreamEvent } from '../types'
import {
  analysingPly,
  asReport,
  connectingState,
  etaMs,
  frontier,
  gameReducer,
  isLive,
  openedState,
  type GameAction,
  type GameState,
} from './game'

function skeletonOf(n: number): MoveSkeleton[] {
  return Array.from({ length: n }, (_, i) => ({
    ply: i + 1,
    move_number: Math.ceil((i + 1) / 2),
    color: i % 2 ? 'black' : 'white',
    san: 'e4',
    uci: 'e2e4',
    ref: `${Math.ceil((i + 1) / 2)}.e4`,
    fen_before: 'f',
    fen_after: 'g',
  })) as MoveSkeleton[]
}

const moveOf = (sk: MoveSkeleton): MoveReport => ({ ...sk, classification: 'best', label: 'Best', symbol: '', short: '', long: '' }) as unknown as MoveReport

const REQUEST = { pgn: '1. e4 e5', game: 2, perspective: 'black' as const }
const HEADERS = { White: 'A', Black: 'B' }

function start(n: number): StreamEvent {
  return { type: 'start', headers: HEADERS, total: n, engine: 'Stockfish 17', settings: 'depth 18', moves: skeletonOf(n) }
}

function run(actions: GameAction[], from: GameState | null = null): GameState {
  return actions.reduce<GameState | null>((state, action) => gameReducer(state, action), from)!
}
const ev = (event: StreamEvent, now: number): GameAction => ({ type: 'event', event, now })
const analysing = (n: number, moves: number, t0 = 1000, step = 500) =>
  run([
    { type: 'connect', request: REQUEST, now: 0 },
    ev(start(n), t0),
    ...skeletonOf(n).slice(0, moves).map((sk, i) => ev({ type: 'move', move: moveOf(sk) }, t0 + step * (i + 1))),
  ])

describe('gameReducer', () => {
  it('starts connecting, with the request kept for "Analyse again" and the reader\'s side', () => {
    const state = run([{ type: 'connect', request: REQUEST, now: 50 }])
    expect(state).toMatchObject({ origin: 'live', status: 'connecting', skeleton: [], analysed: 0, startedAt: 50, request: REQUEST, perspective: 'black' })
    expect(isLive(state)).toBe(true)
    expect(run([{ type: 'connect', request: { pgn: 'x' }, now: 0 }]).perspective).toBeNull()
  })

  it('shows every move as pending when the analysis starts', () => {
    const state = run([{ type: 'connect', request: REQUEST, now: 0 }, ev(start(6), 900)])
    expect(state.status).toBe('analysing')
    expect(state.skeleton).toHaveLength(6)
    expect(state.moves).toEqual(new Array(6).fill(undefined))
    expect(state).toMatchObject({ analysed: 0, startedAt: 900, lastMoveAt: 900, engine: 'Stockfish 17', settings: 'depth 18', headers: HEADERS })
    expect(state.request).toEqual(REQUEST) // survives the start event
  })

  it('moves to queued and back to analysing', () => {
    const queued = run([{ type: 'connect', request: REQUEST, now: 0 }, ev({ type: 'queued' }, 10)])
    expect(queued.status).toBe('queued')
    expect(isLive(queued)).toBe(true)
    expect(run([ev(start(4), 3000)], queued)).toMatchObject({ status: 'analysing', startedAt: 3000 })
  })

  it('fills moves in as they arrive and counts the analysed prefix', () => {
    const state = analysing(6, 3)
    expect(state.analysed).toBe(3)
    expect(state.moves.filter(Boolean)).toHaveLength(3)
    expect(state.lastMoveAt).toBe(2500)
  })

  it('counts only an unbroken run from the start as analysed', () => {
    let state = analysing(6, 2)
    state = run([ev({ type: 'move', move: moveOf(state.skeleton[3]) }, 9000)], state)
    expect(state.analysed).toBe(2) // ply 3 is missing
    state = run([ev({ type: 'move', move: moveOf(state.skeleton[2]) }, 9100)], state)
    expect(state.analysed).toBe(4)
  })

  it('ignores a move outside the game', () => {
    const state = analysing(4, 1)
    const stray = { ...moveOf(state.skeleton[0]), ply: 9 }
    expect(run([ev({ type: 'move', move: stray }, 5)], state)).toBe(state)
    expect(run([ev({ type: 'move', move: { ...stray, ply: 0 } }, 5)], state)).toBe(state)
  })

  it('finishes with the report, keeping the skeleton so a reader mid-game is not reset', () => {
    const state = analysing(4, 4)
    const report = { headers: HEADERS, moves: skeletonOf(4).map(moveOf), engine: 'SF', depth: '18', white: {}, black: {}, key_moments: [1], summary: 's', ending: 'e', opening: null, eco: null } as unknown as GameReport
    const done = run([ev({ type: 'report', report }, 7777)], state)
    expect(done).toMatchObject({ status: 'done', report, analysed: 4, finishedAt: 7777 })
    expect(done.skeleton).toBe(state.skeleton)
    expect(done.moves).toBe(report.moves)
    expect(isLive(done)).toBe(false)
  })

  it('takes the report\'s moves as the skeleton when the lengths differ', () => {
    const state = analysing(4, 1)
    const report = { headers: HEADERS, moves: skeletonOf(6).map(moveOf), white: {}, black: {} } as unknown as GameReport
    expect(run([ev({ type: 'report', report }, 1)], state).skeleton).toBe(report.moves)
  })

  it('fails on a server error event, keeping what was analysed', () => {
    const state = run([ev({ type: 'error', message: 'engine died' }, 8000)], analysing(6, 2))
    expect(state).toMatchObject({ status: 'error', error: 'engine died', errorKind: 'server', analysed: 2, finishedAt: 8000 })
    expect(isLive(state)).toBe(false)
  })

  it('fails with the kind it is given: server by default, connection when the stream is lost', () => {
    const base = analysing(6, 2)
    expect(run([{ type: 'fail', message: 'bad PGN', now: 3 }], base)).toMatchObject({ status: 'error', error: 'bad PGN', errorKind: 'server' })
    expect(run([{ type: 'fail', message: 'lost', kind: 'connection', now: 3 }], base)).toMatchObject({ status: 'error', errorKind: 'connection' })
    expect(run([{ type: 'fail', message: 'x', now: 1 }], null)).toBeNull()
  })

  it('cancels a live analysis, keeps the moves, and ignores events still in flight', () => {
    const state = run([{ type: 'cancel', now: 6000 }], analysing(6, 2))
    expect(state).toMatchObject({ status: 'cancelled', analysed: 2, finishedAt: 6000 })
    expect(isLive(state)).toBe(false)
    const late = run([ev({ type: 'move', move: moveOf(state.skeleton[2]) }, 6100)], state)
    expect(late).toBe(state)
  })

  it('cancels while still connecting or queued, but not a finished or failed game', () => {
    expect(run([{ type: 'connect', request: REQUEST, now: 0 }, { type: 'cancel', now: 5 }]).status).toBe('cancelled')
    expect(run([{ type: 'connect', request: REQUEST, now: 0 }, ev({ type: 'queued' }, 1), { type: 'cancel', now: 5 }]).status).toBe('cancelled')
    const opened = openedState({ headers: HEADERS, moves: [], white: {}, black: {} } as unknown as GameReport, 'file')
    expect(run([{ type: 'cancel', now: 1 }], opened).status).toBe('done')
    const failed = run([ev({ type: 'error', message: 'x' }, 1)], analysing(4, 1))
    expect(run([{ type: 'cancel', now: 2 }], failed).status).toBe('error')
    expect(gameReducer(null, { type: 'cancel', now: 1 })).toBeNull()
  })

  it('opens a finished report as done with everything analysed', () => {
    const report = { headers: HEADERS, moves: skeletonOf(5).map(moveOf), engine: 'SF', depth: 'd', white: {}, black: {} } as unknown as GameReport
    const state = run([{ type: 'open', report, origin: 'sample', sampleId: 'opera', perspective: 'white' }])
    expect(state).toMatchObject({ origin: 'sample', status: 'done', analysed: 5, sampleId: 'opera', perspective: 'white', report })
    expect(state.skeleton).toBe(report.moves)
    expect(run([{ type: 'open', report, origin: 'recent' }]).perspective).toBeNull()
  })

  it('starts over when connecting again (Analyse again)', () => {
    const state = run([{ type: 'connect', request: REQUEST, now: 99 }], analysing(6, 3))
    expect(state).toMatchObject({ status: 'connecting', analysed: 0, skeleton: [], startedAt: 99 })
  })
})

describe('frontier and analysingPly', () => {
  it('is the number of moves analysed', () => {
    expect(frontier(analysing(6, 0))).toBe(0)
    expect(frontier(analysing(6, 4))).toBe(4)
  })

  it('names the ply Stockfish is on, only while analysing', () => {
    expect(analysingPly(analysing(6, 0))).toBe(1)
    expect(analysingPly(analysing(6, 2))).toBe(3)
    expect(analysingPly(analysing(6, 6))).toBeNull() // all moves analysed: the summary is being written
    expect(analysingPly(run([{ type: 'connect', request: REQUEST, now: 0 }]))).toBeNull()
    expect(analysingPly(run([ev({ type: 'queued' }, 1)], run([{ type: 'connect', request: REQUEST, now: 0 }])))).toBeNull()
    expect(analysingPly(run([{ type: 'cancel', now: 9 }], analysing(6, 2)))).toBeNull()
  })
})

describe('etaMs', () => {
  it('is the average time per analysed move times the moves left', () => {
    // 3 moves took 1500 ms: 500 ms each; 7 of 10 are left.
    expect(etaMs(analysing(10, 3))).toBe(3500)
    expect(etaMs(analysing(10, 8))).toBe(1000)
  })

  it('waits for 3 analysed moves before guessing', () => {
    expect(etaMs(analysing(10, 0))).toBeUndefined()
    expect(etaMs(analysing(10, 2))).toBeUndefined()
    expect(etaMs(analysing(10, 3))).toBeDefined()
  })

  it('is undefined when there is nothing left, or the analysis is not running', () => {
    expect(etaMs(analysing(4, 4))).toBeUndefined()
    expect(etaMs(run([{ type: 'cancel', now: 99 }], analysing(10, 5)))).toBeUndefined()
    expect(etaMs(run([{ type: 'connect', request: REQUEST, now: 0 }]))).toBeUndefined()
  })

  it('can aim at a ply: how far away the pending move is', () => {
    const state = analysing(10, 4) // 500 ms per move
    expect(etaMs(state, 5)).toBe(500)
    expect(etaMs(state, 8)).toBe(2000)
    expect(etaMs(state, 4)).toBeUndefined()
  })

  it('counts from when the engine started, not from when the request was sent', () => {
    // Waited 30 s in the queue, then 3 moves took 1.5 s.
    const state = run([
      { type: 'connect', request: REQUEST, now: 0 },
      ev({ type: 'queued' }, 10),
      ev(start(10), 30_000),
      ...skeletonOf(10).slice(0, 3).map((sk, i) => ev({ type: 'move', move: moveOf(sk) }, 30_000 + 500 * (i + 1))),
    ])
    expect(etaMs(state)).toBe(3500)
  })
})

describe('asReport', () => {
  it('accepts a report and fills in what older ones lack', () => {
    const report = asReport({ headers: {}, white: {}, black: {}, moves: skeletonOf(2).map(sk => ({ ...sk, short: 'x' })) })
    expect(report).toMatchObject({ key_moments: [], summary: '', ending: '', opening: null })
  })

  it('rejects anything else', () => {
    expect(asReport(null)).toBeNull()
    expect(asReport('x')).toBeNull()
    expect(asReport({ headers: {}, moves: [] })).toBeNull()
    expect(asReport({ headers: {}, white: {}, black: {}, moves: [{ ply: 1 }] })).toBeNull()
  })

  it('has a connecting state with no moves', () => {
    expect(connectingState(5).skeleton).toEqual([])
  })
})

describe('a provisional skeleton read from the pasted game', () => {
  const request = { pgn: '1. e4 *' }
  const local = { headers: { White: 'A' }, moves: skeletonOf(3) }

  it('opens with every move known and none analysed', () => {
    const state = connectingState(5, request, local)
    expect(state).toMatchObject({ status: 'connecting', provisional: true, analysed: 0, headers: { White: 'A' } })
    expect(state.skeleton).toHaveLength(3)
    expect(state.moves).toHaveLength(3)
    expect(isLive(state)).toBe(true)
  })

  it("is confirmed by the server's start without changing which run it is", () => {
    const state = connectingState(5, request, local)
    const next = gameReducer(state, {
      type: 'event',
      now: 9,
      event: { type: 'start', headers: { White: 'Z' }, total: 4, engine: 'SF', settings: 'd', moves: skeletonOf(4) },
    })!
    expect(next).toMatchObject({ status: 'analysing', provisional: false, runId: 5, headers: { White: 'Z' } })
    expect(next.skeleton).toHaveLength(4)
  })

  it('is thrown away when the server refuses the game, so the paste screen shows the error', () => {
    const failed = gameReducer(connectingState(5, request, local), { type: 'fail', message: 'Bad PGN', now: 6 })!
    expect(failed).toMatchObject({ status: 'error', error: 'Bad PGN', skeleton: [], provisional: false })
  })

  it('is kept, with the error, once the server has confirmed it and then fails', () => {
    const started = gameReducer(connectingState(5, request, local), {
      type: 'event',
      now: 6,
      event: { type: 'start', headers: {}, total: 3, engine: 'SF', settings: 'd', moves: skeletonOf(3) },
    })!
    const failed = gameReducer(started, { type: 'fail', message: 'Lost', kind: 'connection', now: 7 })!
    expect(failed.skeleton).toHaveLength(3)
    expect(failed.status).toBe('error')
  })
})
