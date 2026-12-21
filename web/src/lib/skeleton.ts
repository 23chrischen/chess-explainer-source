// The moves of a pasted game, read in the browser, so the review screen can open the instant "Analyse game" is
// pressed instead of after the server has answered. The server's `start` event is still the authority: it replaces this.

import { Chess } from 'chessops/chess'
import { makeFen, parseFen } from 'chessops/fen'
import { parsePgn, startingPosition } from 'chessops/pgn'
import { makeSan, parseSan } from 'chessops/san'
import { makeUci } from 'chessops/util'

import type { MoveSkeleton } from '../types'
import { splitGames } from './pgn'

export interface LocalGame {
  headers: Record<string, string>
  moves: MoveSkeleton[]
}

/** The moves of game number `game` (1-based) in `pgn`, or null when they cannot be read here (no moves, an illegal
 * move, an unusual start). The caller then waits for the server, which gives the proper error. */
export function localSkeleton(pgn: string, game = 1): LocalGame | null {
  try {
    const text = splitGames(pgn)[game - 1]?.text ?? pgn
    const parsed = parsePgn(text)[0]
    if (!parsed) return null
    const start = startingPosition(parsed.headers)
    if (start.isErr) return null
    const pos = start.value
    if (!(pos instanceof Chess) || !parseFen(makeFen(pos.toSetup())).isOk) return null

    const moves: MoveSkeleton[] = []
    for (const node of parsed.moves.mainline()) {
      const move = parseSan(pos, node.san)
      if (!move) return null
      const white = pos.turn === 'white'
      const number = pos.fullmoves
      const san = makeSan(pos, move)
      const fenBefore = makeFen(pos.toSetup())
      const ply = moves.length + 1
      pos.play(move)
      moves.push({
        ply,
        move_number: number,
        color: white ? 'white' : 'black',
        san,
        uci: makeUci(move),
        ref: `${number}.${white ? '' : '..'}${san}`,
        fen_before: fenBefore,
        fen_after: makeFen(pos.toSetup()),
      })
    }
    if (!moves.length) return null
    return { headers: Object.fromEntries(parsed.headers), moves }
  } catch {
    return null
  }
}
