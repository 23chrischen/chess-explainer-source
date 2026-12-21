// Where N, Shift+N, [ ], "Next mistake", "Start the review" and the quality
// table's counts take the reader (spec §7.13–7.17, §10). Only analysed moves
// count, so the same code works while a game is still streaming in.

import type { Classification, MoveReport, MoveSkeleton, Side } from '../types'
import { isError } from './classification'
import { classPlural, refWithSymbol } from './format'

export interface NavInput {
  skeleton: MoveSkeleton[]
  /** Analysed moves by index; undefined where Stockfish has not reached yet. */
  moves: (MoveReport | undefined)[]
  /** Indices into `moves` from the finished report. Undefined until the report exists. */
  keyMoments?: number[]
}

export interface NavTarget {
  ply: number
  /** "19.Nxf6+" */
  ref: string
  /** "19.Nxf6+??": for buttons and rows that show the engine's symbol. */
  refSymbol: string
  cls?: Classification
}

function targetOf(move: MoveSkeleton | MoveReport): NavTarget {
  const analysed = 'classification' in move ? move : undefined
  return {
    ply: move.ply,
    ref: move.ref,
    refSymbol: refWithSymbol({ ref: move.ref, symbol: analysed?.symbol }),
    cls: analysed?.classification,
  }
}

function analysedMoves(nav: NavInput): MoveReport[] {
  return nav.moves.filter((m): m is MoveReport => !!m)
}

/** Analysed inaccuracies, mistakes, misses and blunders of either side. */
export function analysedErrors(nav: NavInput): MoveReport[] {
  return analysedMoves(nav).filter(m => isError(m.classification))
}

/** The plies N / Shift+N visit. */
export function errorPlies(nav: NavInput): number[] {
  return analysedErrors(nav).map(m => m.ply)
}

/** The key moments' plies. Until the report exists there are none, so the
 * errors found so far stand in (the rail's "Mistakes so far"). */
export function keyMomentPlies(nav: NavInput): number[] {
  if (!nav.keyMoments) return errorPlies(nav)
  return nav.keyMoments
    .map(i => i + 1)
    .filter(ply => !!nav.moves[ply - 1])
    .sort((a, b) => a - b)
}

/** Key moments (or, while live, mistakes so far) for the rail. */
export function railItems(nav: NavInput): { title: 'Key moments' | 'Mistakes so far'; items: NavTarget[] } {
  const items = keyMomentPlies(nav).map(ply => targetOf(nav.moves[ply - 1]!))
  return { title: nav.keyMoments ? 'Key moments' : 'Mistakes so far', items }
}

/** "Key moment 2 of 4" for the move at `ply`; null when it is not one. */
export function keyMomentPosition(nav: NavInput, ply: number): { n: number; of: number } | null {
  const plies = keyMomentPlies(nav)
  const at = plies.indexOf(ply)
  return nav.keyMoments && at >= 0 ? { n: at + 1, of: plies.length } : null
}

function step(plies: number[], from: number, dir: 1 | -1, moves: (MoveReport | undefined)[]): NavTarget | null {
  const ply = dir === 1 ? plies.find(p => p > from) : [...plies].reverse().find(p => p < from)
  const move = ply === undefined ? undefined : moves[ply - 1]
  return move ? targetOf(move) : null
}

/** The next (or, with dir -1, previous) analysed error of either side after `ply`. */
export function nextError(nav: NavInput, ply: number, dir: 1 | -1 = 1): NavTarget | null {
  return step(errorPlies(nav), ply, dir, nav.moves)
}

/** The next (or previous) key moment. */
export function nextKeyMoment(nav: NavInput, ply: number, dir: 1 | -1 = 1): NavTarget | null {
  return step(keyMomentPlies(nav), ply, dir, nav.moves)
}

/** The next move of `side` with class `cls` after `ply`, wrapping to the
 * first when there is none after it (a quality-table count). Null when the
 * side has no such move. */
export function nextOfClass(
  nav: NavInput,
  ply: number,
  side: Side,
  cls: Classification,
): (NavTarget & { wrapped: boolean }) | null {
  const matches = analysedMoves(nav).filter(m => m.color === side && m.classification === cls)
  const later = matches.find(m => m.ply > ply)
  const move = later ?? matches[0]
  return move ? { ...targetOf(move), wrapped: !later } : null
}

/** What "Start the review" opens: the first key moment, else the first error,
 * else move 1. Null for a game without moves. */
export function startTarget(nav: NavInput): NavTarget | null {
  const key = nav.keyMoments ? keyMomentPlies(nav)[0] : undefined
  const ply = key ?? errorPlies(nav)[0] ?? 1
  const move = nav.moves[ply - 1] ?? nav.skeleton[ply - 1]
  return move ? targetOf(move) : null
}

/** The secondary button of the controls row and the mobile bar (§7.7, §7.15):
 * the next mistake; when none is left, the next key moment in a game that has
 * no mistakes at all; else back to the overview. */
export type NextAction =
  | { kind: 'mistake' | 'keyMoment'; label: string; target: NavTarget }
  | { kind: 'overview'; label: 'Back to overview' }

export function nextAction(nav: NavInput, ply: number): NextAction {
  const error = nextError(nav, ply)
  if (error) return { kind: 'mistake', label: `Next mistake · ${error.refSymbol}`, target: error }
  if (errorPlies(nav).length === 0) {
    const key = nextKeyMoment(nav, ply)
    if (key) return { kind: 'keyMoment', label: `Next key moment · ${key.refSymbol}`, target: key }
  }
  return { kind: 'overview', label: 'Back to overview' }
}

/** Announced when N, Shift+N, [ or ] finds nothing: "No more mistakes after
 * 27.Qxc7." / "No mistakes before 9.Bg5." / "No more key moments." */
export function nothingLeftMessage(
  what: 'mistake' | 'keyMoment',
  dir: 1 | -1,
  ply: number,
  skeleton: MoveSkeleton[],
): string {
  if (what === 'keyMoment') return 'No more key moments.'
  const ref = skeleton[ply - 1]?.ref
  if (dir === 1) return ref ? `No more mistakes after ${ref}.` : 'No mistakes found.'
  return ref ? `No mistakes before ${ref}.` : 'No mistakes before the start.'
}

/** Accessible name of a quality-table count: "White's mistakes: 2. Go to the next one." */
export function countLabel(side: Side, cls: Classification, count: number): string {
  return `${side === 'white' ? "White's" : "Black's"} ${classPlural(cls)}: ${count}. Go to the next one.`
}
