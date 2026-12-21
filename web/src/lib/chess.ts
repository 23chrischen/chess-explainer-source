// Small chess helpers on top of chessops (Lichess's rules library).

import type { Key } from '@lichess-org/chessground/types'
import { Chess } from 'chessops/chess'
import { chessgroundDests } from 'chessops/compat'
import { makeFen, parseFen } from 'chessops/fen'
import { makeSan } from 'chessops/san'
import { makeSquare, parseSquare, parseUci } from 'chessops/util'

import type { Side } from '../types'

/** One position along a line of moves. */
export interface LineStep {
  fen: string // after the move
  uci: string
  san: string
  lastMove: [Key, Key]
  check: boolean
  end?: 'checkmate' | 'stalemate'
}

/** "e2e4" -> ["e2", "e4"] (castling stays king-from/king-to). */
export function uciSquares(uci: string): [Key, Key] {
  return [uci.slice(0, 2) as Key, uci.slice(2, 4) as Key]
}

export function turnOf(fen: string): Side {
  return fen.split(' ')[1] === 'b' ? 'black' : 'white'
}

/** Is the side to move in check after a move written in SAN? */
export function sanGivesCheck(san: string): boolean {
  return /[+#]$/.test(san)
}

/** Replay `ucis` from `fen`, stopping at the first illegal move. */
export function replayLine(fen: string, ucis: string[]): LineStep[] {
  const setup = parseFen(fen)
  if (setup.isErr) return []
  const position = Chess.fromSetup(setup.value)
  if (position.isErr) return []
  const pos = position.value
  const steps: LineStep[] = []
  for (const uci of ucis) {
    const move = parseUci(uci)
    if (!move || !pos.isLegal(move)) break
    const san = makeSan(pos, move)
    pos.play(move)
    steps.push({
      fen: makeFen(pos.toSetup()),
      uci,
      san,
      lastMove: uciSquares(uci),
      check: pos.isCheck(),
      end: pos.isCheckmate() ? 'checkmate' : pos.isStalemate() ? 'stalemate' : undefined,
    })
  }
  return steps
}

/** The board after the side to move passes (for showing a threat: what the
 * player who just moved would do with a second move in a row). */
export function passTurn(fen: string): string {
  const parts = fen.split(' ')
  parts[1] = parts[1] === 'w' ? 'b' : 'w'
  parts[3] = '-' // a pass forfeits en passant
  return parts.join(' ')
}

const VALUES: Record<string, number> = { p: 1, n: 3, b: 3, r: 5, q: 9 }

/** Material balance from White's point of view (pawns = 1). */
export function materialBalance(fen: string): number {
  let balance = 0
  for (const ch of fen.split(' ')[0]) {
    const value = VALUES[ch.toLowerCase()]
    if (value) balance += ch === ch.toUpperCase() ? value : -value
  }
  return balance
}

/** Pieces each side has captured (lowercase role letters, most valuable first).
 * A promoted pawn is not a capture, so each promotion cancels one missing pawn. */
export function capturedPieces(fen: string): Record<Side, string[]> {
  const start: Record<string, number> = { p: 8, n: 2, b: 2, r: 2, q: 1 }
  const count: Record<string, number> = {}
  for (const ch of fen.split(' ')[0]) if (/[pnbrqPNBRQ]/.test(ch)) count[ch] = (count[ch] ?? 0) + 1
  const taken = (pieceCase: (s: string) => string) => {
    const have = (role: string) => count[pieceCase(role)] ?? 0
    let promoted = 0
    for (const role of ['q', 'r', 'b', 'n']) promoted += Math.max(0, have(role) - start[role])
    const out: string[] = []
    for (const role of ['q', 'r', 'b', 'n', 'p']) {
      let missing = Math.max(0, start[role] - have(role))
      if (role === 'p') missing = Math.max(0, missing - promoted)
      for (let i = 0; i < missing; i++) out.push(role)
    }
    return out
  }
  // White has captured black pieces and vice versa.
  return { white: taken(r => r), black: taken(r => r.toUpperCase()) }
}

/** What a player plate shows for a position: the pieces `side` has captured
 * and, when `side` is the one ahead, by how many pawns. */
export function sideMaterial(fen: string, side: Side): { captured: string[]; lead: number } {
  const balance = materialBalance(fen) * (side === 'white' ? 1 : -1)
  return { captured: capturedPieces(fen)[side], lead: Math.max(0, balance) }
}

/** Legal moves of the side to move, in chessground's format. */
export function legalDests(fen: string): Map<Key, Key[]> {
  const setup = parseFen(fen)
  if (setup.isErr) return new Map()
  const position = Chess.fromSetup(setup.value)
  if (position.isErr) return new Map()
  return chessgroundDests(position.value) as Map<Key, Key[]>
}

/** Turn a move made on the board into standard UCI: castling as the king's
 * two-square move (chessground also allows king-takes-rook), promotions to a
 * queen. */
export function boardMoveToUci(fen: string, orig: Key, dest: Key): string {
  const setup = parseFen(fen)
  if (setup.isErr) return orig + dest
  const board = setup.value.board
  const from = parseSquare(orig)
  const to = parseSquare(dest)
  if (from === undefined || to === undefined) return orig + dest
  const piece = board.get(from)
  if (piece?.role === 'king') {
    const target = board.get(to)
    if (target?.role === 'rook' && target.color === piece.color) {
      const file = to > from ? 'g' : 'c'
      return orig + file + orig[1]
    }
  }
  if (piece?.role === 'pawn' && (dest[1] === '8' || dest[1] === '1')) return orig + dest + 'q'
  return orig + dest
}

/** The square of `color`'s king, or undefined when the FEN has none. */
export function kingSquare(fen: string, color: Side): Key | undefined {
  const setup = parseFen(fen)
  if (setup.isErr) return undefined
  const king = setup.value.board.king.intersect(setup.value.board[color]).first()
  return king === undefined ? undefined : (makeSquare(king) as Key)
}

/** Whether the side to move has been checkmated or stalemated. */
export function gameEnd(fen: string): 'checkmate' | 'stalemate' | undefined {
  const setup = parseFen(fen)
  if (setup.isErr) return undefined
  const position = Chess.fromSetup(setup.value)
  if (position.isErr) return undefined
  return position.value.isCheckmate() ? 'checkmate' : position.value.isStalemate() ? 'stalemate' : undefined
}
