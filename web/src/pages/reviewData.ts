// What the Review page computes for its components, as plain functions so it can be tested without a browser.

import type { PendingInfo } from '../components/review/PendingBody'
import type { PlayerPlateProps } from '../components/review/PlayerPlate'
import type { ProgressHeaderProps } from '../components/review/ProgressHeader'
import type { StageEval } from '../components/review/Stage'
import { sideMaterial } from '../lib/chess'
import { isError } from '../lib/classification'
import { evalAfter, evalBarData, evalBefore, playerName, progressLabel } from '../lib/format'
import { etaMs, type GameState } from '../lib/game'
import type { BoardView } from '../lib/useReview'
import type { GameReport, MoveReport, MoveSkeleton, Side } from '../types'

/** Why the move at `ply` has no explanation yet; null when it has one (or at the start position). */
export function pendingInfo(game: GameState, ply: number): PendingInfo | null {
  if (ply <= 0 || game.moves[ply - 1]) return null
  if (game.status === 'cancelled' || game.status === 'error') {
    return { state: 'stopped', stoppedAt: progressLabel(game.skeleton, game.analysed), cause: game.status === 'error' ? 'error' : 'cancelled' }
  }
  if (game.status === 'connecting' || game.status === 'queued') return { state: 'queued' }
  const frontierRef = game.skeleton[game.analysed]?.ref
  // The move Stockfish is on has no wait to announce, only the spinner.
  if (ply === game.analysed + 1) return { state: 'analysing', frontierRef }
  return { state: 'waiting', frontierRef, etaMs: etaMs(game, ply) }
}

/** The progress header's state, or null for a game that was opened rather than analysed (and for a finished one). */
export function progressStatus(game: GameState): ProgressHeaderProps['status'] | null {
  if (game.origin !== 'live') return null
  switch (game.status) {
    case 'done':
      return null
    case 'connecting':
      return 'connecting'
    case 'queued':
      return 'queued'
    case 'cancelled':
      return 'cancelled'
    case 'error':
      return 'error'
    case 'analysing':
      return 'analysing'
  }
}

/** The two player plates for the position shown: the top one is the side at the top of the board. */
export function platesFor(args: {
  headers: Record<string, string>
  report: GameReport | null
  view: BoardView
  orientation: Side
}): { top: PlayerPlateProps; bottom: PlayerPlateProps } {
  const { headers, report, view, orientation } = args
  const plate = (side: Side): PlayerPlateProps => {
    const { captured, lead } = sideMaterial(view.fen, side)
    return {
      side,
      name: playerName(headers, side),
      accuracy: report ? report[side].accuracy : null,
      toMove: !view.end && view.turnColor === side,
      mated: view.end === 'checkmate' && view.turnColor === side,
      captured,
      materialLead: lead,
      pending: !report,
    }
  }
  return { top: plate(orientation === 'white' ? 'black' : 'white'), bottom: plate(orientation) }
}

/** The eval bar, plus the exact figure its accessible name reads. In a preview the bar is neutral, except on a
 * checkmate step, which fills it for the winner. */
export function evalFor(moves: (MoveReport | undefined)[], ply: number, view: BoardView, previewing: boolean): StageEval {
  const data = evalBarData(moves, ply, previewing ? { end: view.end, turnColor: view.turnColor } : null)
  if (previewing) return { ...data, evalText: data.label }
  const move = ply === 0 ? moves[0] : moves[ply - 1]
  if (!move) return data
  return { ...data, evalText: ply === 0 ? evalBefore(move) : evalAfter(move) }
}

/** Was the move a line is anchored to ("19.Nxf6+") an error? It decides whether a reply reads "Punished by" or
 * "Expected". The explained move is not always the one on the board (a link in the overview), so it is looked up
 * by its reference. */
export function anchorIsError(skeleton: MoveSkeleton[], moves: (MoveReport | undefined)[], anchor: string): boolean {
  if (!anchor) return false
  const at = skeleton.findIndex(m => m.ref === anchor)
  const move = at >= 0 ? moves[at] : undefined
  return !!move && isError(move.classification)
}
