// SPDX-License-Identifier: AGPL-3.0-or-later
// Maia-3's input encoding and move vocabulary, ported from the maia3 package (https://github.com/CSSLab/maia3:
// dataset.py tokenize_board / get_historical_tokens, utils.py get_all_possible_moves / mirror_move). Maia-3 is
// AGPL-3, so this port is too, like chess_explainer/maia3_bridge.py, which does the same with the package itself.

/** Positions the network looks at, the current one included. */
export const HISTORY = 8
/** Values per square: 12 piece planes per position, then one clock value (always 0 here, as in the bridge). */
export const DIM = HISTORY * 12 + 1
/** Every move the network has an output for: from-to over all square pairs, then White's promotions. */
export const VOCAB_SIZE = 64 * 64 + 8 * 8 * 4

const PIECES = 'pnbrqk' // python-chess's PIECE_MAP order: pawn 1 ... king 6
const PROMOTIONS = 'qrbn'

const square = (name: string) => (name.charCodeAt(1) - 49) * 8 + (name.charCodeAt(0) - 97)

/** A move in the network's vocabulary (the board seen from White's side), as its output index. */
export function moveIndex(uci: string): number {
  const from = square(uci.slice(0, 2))
  const to = square(uci.slice(2, 4))
  if (uci.length === 4) return from * 64 + to
  const piece = PROMOTIONS.indexOf(uci[4])
  if (from >> 3 !== 6 || to >> 3 !== 7 || piece < 0) throw new Error(`not in Maia-3's vocabulary: ${uci}`)
  return 4096 + ((from & 7) * 8 + (to & 7)) * 4 + piece
}

/** The move as the network sees it when Black is to move (the board flipped top to bottom). */
export function mirrorMove(uci: string): string {
  const flip = (rank: string) => String(9 - Number(rank))
  return uci[0] + flip(uci[1]) + uci[2] + flip(uci[3]) + uci.slice(4)
}

/** One position's 64 x 12 piece planes, written into `out` (64 x DIM) at plane offset `slot * 12`. The board is
 * seen from the mover's side: when Black is to move it is mirrored (flipped and the colours swapped). */
function writePosition(fen: string, out: Float32Array, slot: number): void {
  const [placement, turn] = fen.split(' ')
  const black = turn === 'b'
  const rows = placement.split('/')
  if (rows.length !== 8) throw new Error(`bad FEN: ${fen}`)
  for (let r = 0; r < 8; r++) {
    const rank = 7 - r
    let file = 0
    for (const ch of rows[r]) {
      if (ch >= '1' && ch <= '8') {
        file += Number(ch)
        continue
      }
      const lower = ch.toLowerCase()
      const type = PIECES.indexOf(lower)
      if (type < 0 || file > 7) throw new Error(`bad FEN: ${fen}`)
      const white = ch !== lower
      const sq = (black ? 7 - rank : rank) * 8 + file
      const plane = type + (white !== black ? 0 : 6) // the mover's pieces first
      out[sq * DIM + slot * 12 + plane] = 1
      file++
    }
  }
}

/** The network's input for one position: `fens` are it and up to HISTORY - 1 before it, oldest first. Short
 * histories are padded with the oldest position, as the package does for inference. */
export function encode(fens: string[]): Float32Array {
  const recent = fens.slice(-HISTORY)
  if (!recent.length) throw new Error('no position')
  const out = new Float32Array(64 * DIM)
  const pad = HISTORY - recent.length
  for (let slot = 0; slot < HISTORY; slot++) writePosition(recent[Math.max(0, slot - pad)], out, slot)
  return out
}

/** Each output row (logits over the vocabulary) as probabilities over `legal` (UCI, real board), which is what
 * the bridge answers. */
export function legalProbabilities(logits: Float32Array, rows: number, legal: string[], blackToMove: boolean): number[][] {
  const index = legal.map(m => moveIndex(blackToMove ? mirrorMove(m) : m))
  const out: number[][] = []
  for (let r = 0; r < rows; r++) {
    const base = r * VOCAB_SIZE
    const values = index.map(i => logits[base + i])
    const top = Math.max(...values)
    const exps = values.map(v => Math.exp(v - top))
    const sum = exps.reduce((a, b) => a + b, 0)
    out.push(exps.map(e => Math.round((e / sum) * 1e5) / 1e5))
  }
  return out
}
