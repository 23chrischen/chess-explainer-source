// Trying moves on the review board: a move played on the board starts a side
// line from the position shown ("Your line"), or continues the line shown.

import type { MoveSkeleton } from '../types'
import { replayLine } from './chess'
import { refAt, type ResolvedLine } from './moveLinks'
import type { LinePreview } from './useReview'

export type BoardMoveResult =
  /** The move is the game's own next move: step the game forward. */
  | { kind: 'game'; ply: number }
  /** Show this line, at this step. */
  | { kind: 'line'; line: ResolvedLine; index: number }
  /** Not a legal move here (the board only offers legal ones, so this is a stale position). */
  | { kind: 'illegal' }

/** What a move `uci` played on the board does, given the game ply shown and the line previewed (if any).
 *
 * - From the game: the game's own next move steps the game; any other move starts "Your line" from that position.
 * - From a line: the line's own next move steps the line; any other move drops the rest of the line and plays the
 *   new move instead. The line keeps where it started, and becomes "Your line" (an engine line the reader has
 *   changed is no longer the engine's). */
export function playOnBoard(skeleton: MoveSkeleton[], ply: number, preview: LinePreview | null, uci: string): BoardMoveResult {
  if (!preview) {
    const next = skeleton[ply]
    if (next && next.uci === uci) return { kind: 'game', ply: ply + 1 }
    const fen = ply > 0 ? skeleton[ply - 1].fen_after : skeleton[0]?.fen_before
    if (!fen) return { kind: 'illegal' }
    const steps = replayLine(fen, [uci])
    if (!steps.length) return { kind: 'illegal' }
    const anchor = ply > 0 ? skeleton[ply - 1].ref : ''
    return { kind: 'line', line: { startFen: fen, startPly: ply + 1, steps, inGame: false, kind: 'explore', anchor }, index: 0 }
  }
  const { line, index } = preview
  if (line.steps[index + 1]?.uci === uci) return { kind: 'line', line, index: index + 1 }
  const fen = index >= 0 ? line.steps[index].fen : line.startFen
  const added = replayLine(fen, [uci])
  if (!added.length) return { kind: 'illegal' }
  const steps = [...line.steps.slice(0, index + 1), ...added]
  return { kind: 'line', line: { ...branchLabel(skeleton, line), startFen: line.startFen, startPly: line.startPly, steps, inGame: false }, index: steps.length - 1 }
}

/** How a line the reader changed is labelled. A line that starts from a position of the game reads "Your line ·
 * after 14.d6"; one that doesn't (a threat: the same side moving twice) keeps its origin ("Your line · what 20.Ng5
 * threatens"). */
function branchLabel(skeleton: MoveSkeleton[], line: ResolvedLine): Pick<ResolvedLine, 'kind' | 'anchor' | 'base'> {
  if (line.kind === 'explore') return { kind: 'explore', anchor: line.anchor, base: line.base }
  const own = line.startPly - 1
  const at = skeleton[own]?.fen_before === line.startFen ? own : skeleton.findIndex(m => m.fen_before === line.startFen)
  const last = skeleton[skeleton.length - 1]
  if (at >= 0) return { kind: 'explore', anchor: at > 0 ? skeleton[at - 1].ref : '' }
  if (last && last.fen_after === line.startFen) return { kind: 'explore', anchor: last.ref }
  return { kind: 'explore', anchor: line.anchor, base: line.kind }
}

// ---------------------------------------------------------------------------
// Explaining a move of the reader's line. The request is "explain this one move from this position", which today the
// server answers with the same explainer as a game, and an in-browser engine can answer the same way later.

/** A one-move game: the position before the move as a FEN header, then the move. */
export function onePlyPgn(fenBefore: string, san: string): string {
  const [, turn, , , , full] = fenBefore.split(' ')
  const number = Number(full) || 1
  return `[SetUp "1"]\n[FEN "${fenBefore}"]\n\n${number}${turn === 'b' ? '...' : '.'} ${san} *\n`
}

/** The move of `line` at `index` as a request: the position before it, its SAN, and its ply in game numbering. */
export function stepRequest(
  line: ResolvedLine,
  index: number,
): { key: string; fenBefore: string; san: string; ply: number; ref: string } | null {
  const step = line.steps[index]
  if (!step) return null
  const fenBefore = index > 0 ? line.steps[index - 1].fen : line.startFen
  const ply = line.startPly + index
  return { key: `${fenBefore}|${step.uci}`, fenBefore, san: step.san, ply, ref: refAt(ply, step.san) }
}
