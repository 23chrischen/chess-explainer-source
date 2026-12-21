// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages between the page and the Maia-3 worker (maiaWorker.ts).

/** What chess_explainer/browser.py asks (its `maia` hook): the bridge's request plus the legal moves, which Python
 * already knows. */
export interface MaiaQuery {
  /** The position and up to 7 before it, oldest first. */
  fens: string[]
  /** The legal moves (UCI) to give probabilities for. */
  moves: string[]
  /** The mover's ratings: one row of probabilities each. */
  self: number[]
  oppo: number
}

export type ToMaia = { type: 'load'; base: string } | ({ type: 'query'; id: number } & MaiaQuery)

export type MaiaReply =
  | { type: 'ready' }
  | { type: 'failed'; message: string }
  | { type: 'answer'; id: number; moves?: string[]; p?: number[][]; error?: string }
