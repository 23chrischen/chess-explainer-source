// The game being viewed: either a finished report (opened from a file, a
// sample or the recent list) or a live analysis streaming in move by move.

import type { GameReport, MoveReport, MoveSkeleton, Perspective, StreamEvent } from '../types'
import type { AnalyseOptions } from './api'
import type { LocalGame } from './skeleton'

export type GameStatus = 'connecting' | 'queued' | 'analysing' | 'done' | 'error' | 'cancelled'
export type GameOrigin = 'live' | 'file' | 'sample' | 'recent'
/** `server`: the engine or the server reported a problem. `connection`: the stream was lost. */
export type ErrorKind = 'server' | 'connection'

export interface GameState {
  origin: GameOrigin
  status: GameStatus
  headers: Record<string, string>
  skeleton: MoveSkeleton[] // every move, known before it is analysed
  moves: (MoveReport | undefined)[] // analysed moves, by index
  analysed: number // how many moves (from the start) are analysed
  report: GameReport | null // the full report, once complete
  engine: string
  settings: string
  error: string
  errorKind?: ErrorKind
  /** Names this analysis for as long as it is on screen, whatever the server's `start` event changes. */
  runId: number
  /** The moves came from the pasted PGN, read in the browser; the server has not confirmed them yet. */
  provisional?: boolean
  startedAt: number // when the engine started (the `start` event)
  lastMoveAt: number // when the latest move arrived
  finishedAt: number
  sampleId?: string
  /** What was asked of the server, kept for "Analyse again". */
  request?: AnalyseOptions
  /** The reader's side; null is neutral. */
  perspective: Perspective
}

export type GameAction =
  | { type: 'open'; report: GameReport; origin: Exclude<GameOrigin, 'live'>; sampleId?: string; perspective?: Perspective }
  | { type: 'connect'; request: AnalyseOptions; now: number; local?: LocalGame | null }
  | { type: 'event'; event: StreamEvent; now: number }
  | { type: 'fail'; message: string; kind?: ErrorKind; now: number }
  | { type: 'cancel'; now: number }

export function openedState(
  report: GameReport,
  origin: Exclude<GameOrigin, 'live'>,
  sampleId?: string,
  perspective: Perspective = null,
): GameState {
  return {
    origin,
    status: 'done',
    headers: report.headers,
    skeleton: report.moves,
    moves: report.moves,
    analysed: report.moves.length,
    report,
    engine: report.engine,
    settings: report.depth,
    error: '',
    runId: 0,
    startedAt: 0,
    lastMoveAt: 0,
    finishedAt: 0,
    sampleId,
    perspective,
  }
}

/** A live analysis that has been asked for. With `local` (the pasted game read in the browser) the review screen can
 * show the moves at once; without it, there is nothing to show until the server's `start` event. */
export function connectingState(now: number, request?: AnalyseOptions, local?: LocalGame | null): GameState {
  const skeleton = local?.moves ?? []
  return {
    origin: 'live',
    status: 'connecting',
    headers: local?.headers ?? {},
    skeleton,
    provisional: !!local,
    moves: new Array(skeleton.length).fill(undefined),
    analysed: 0,
    report: null,
    engine: '',
    settings: '',
    error: '',
    runId: now,
    startedAt: now,
    lastMoveAt: now,
    finishedAt: 0,
    request,
    perspective: request?.perspective ?? null,
  }
}

export function gameReducer(state: GameState | null, action: GameAction): GameState | null {
  switch (action.type) {
    case 'open':
      return openedState(action.report, action.origin, action.sampleId, action.perspective ?? null)
    case 'connect':
      return connectingState(action.now, action.request, action.local)
    case 'fail':
      // Refused before the server confirmed the game (bad PGN, busy, unreachable): the moves read here are not a game
      // worth showing, and the paste screen is where the reader fixes it.
      if (state?.provisional && state.status === 'connecting') {
        return { ...state, skeleton: [], moves: [], headers: {}, provisional: false, status: 'error', error: action.message, errorKind: action.kind ?? 'server', finishedAt: action.now }
      }
      return state && { ...state, status: 'error', error: action.message, errorKind: action.kind ?? 'server', finishedAt: action.now }
    case 'cancel':
      return state && isLive(state) ? { ...state, status: 'cancelled', finishedAt: action.now } : state
    case 'event':
      // Events still in flight when the reader cancelled must not revive the analysis.
      return state && state.status !== 'cancelled' ? applyEvent(state, action.event, action.now) : state
  }
}

function applyEvent(state: GameState, event: StreamEvent, now: number): GameState {
  switch (event.type) {
    case 'start':
      return {
        ...state,
        status: 'analysing',
        provisional: false,
        headers: event.headers,
        skeleton: event.moves,
        moves: new Array(event.moves.length).fill(undefined),
        analysed: 0,
        engine: event.engine,
        settings: event.settings,
        startedAt: now,
        lastMoveAt: now,
      }
    case 'queued':
      return { ...state, status: 'queued' }
    case 'move': {
      const index = event.move.ply - 1
      if (index < 0 || index >= state.skeleton.length) return state
      const moves = state.moves.slice()
      moves[index] = event.move
      let analysed = state.analysed
      while (analysed < moves.length && moves[analysed]) analysed++
      return { ...state, status: 'analysing', moves, analysed, lastMoveAt: now }
    }
    case 'report':
      return {
        ...state,
        status: 'done',
        report: event.report,
        headers: event.report.headers,
        moves: event.report.moves,
        // Keep the skeleton's identity so a reader mid-game is not sent back to the start.
        skeleton: state.skeleton.length === event.report.moves.length ? state.skeleton : event.report.moves,
        analysed: event.report.moves.length,
        finishedAt: now,
      }
    case 'error':
      return { ...state, status: 'error', error: event.message, errorKind: 'server', finishedAt: now }
  }
}

export function isLive(state: GameState): boolean {
  return state.status === 'connecting' || state.status === 'queued' || state.status === 'analysing'
}

/** How many moves, from the start, are analysed: where the graph's unanalysed
 * region begins. */
export function frontier(state: GameState): number {
  return state.analysed
}

/** The ply Stockfish is working on (1-based), or null when nothing is being
 * analysed: not started, queued, finished, cancelled or failed. */
export function analysingPly(state: GameState): number | null {
  return state.status === 'analysing' && state.analysed < state.skeleton.length ? state.analysed + 1 : null
}

/** Fewer analysed moves than this give no useful rate. */
const ETA_MIN_MOVES = 3

/** How long until ply `until` (default: the last) is analysed: the average
 * time per analysed move so far times the moves left. Undefined when the
 * analysis is not running or has too few moves to tell. */
export function etaMs(state: GameState, until: number = state.skeleton.length): number | undefined {
  if (state.status !== 'analysing' || state.analysed < ETA_MIN_MOVES) return undefined
  const perMove = (state.lastMoveAt - state.startedAt) / state.analysed
  const left = until - state.analysed
  return left > 0 && perMove > 0 ? perMove * left : undefined
}

/** Check that parsed JSON looks like a chess-explainer report. */
export function asReport(data: unknown): GameReport | null {
  if (!data || typeof data !== 'object') return null
  const r = data as Partial<GameReport>
  if (!r.headers || !Array.isArray(r.moves) || !r.white || !r.black) return null
  if (r.moves.length && (typeof r.moves[0].fen_before !== 'string' || typeof r.moves[0].short !== 'string')) return null
  return { key_moments: [], summary: '', ending: '', opening: null, eco: null, engine: '', depth: '', ...r } as GameReport
}
