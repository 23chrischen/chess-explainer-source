// Practice mode: the reader's own mistakes as puzzles. Each puzzle is the position before a mistake, blunder or miss;
// the reader tries to find a better move on the board. A move the report already knows (the engine's best, or a
// "Better was" option nearly as good) is judged at once; any other is sent to the explainer like a move tried on the
// board, and its class decides.

import { classStyle } from './classification'
import { refAt } from './moveLinks'
import { replayLine } from './chess'
import type { Classification, MoveReport, Perspective, Side } from '../types'

/** The classes a puzzle is made from. Inaccuracies are left out: their better move is often a matter of taste. */
const PUZZLE_CLASSES = new Set<Classification>(['mistake', 'miss', 'blunder'])
/** A move the explainer puts in one of these classes solves the puzzle. */
const SOLVING = new Set<Classification>(['brilliant', 'great', 'best', 'excellent', 'good', 'book', 'forced'])
/** A "Better was" option this close to the best (in expected score, 0-1) counts as an answer. */
const NEAR_BEST = 0.03

export interface Puzzle {
  /** The game's ply of the mistake (1-based); the board shows the position before it, ply - 1. */
  ply: number
  color: Side
  fen: string
  /** The move played in the game, with its symbol: "12...Qf6?". */
  played: string
  playedUci: string
  classification: Classification
  /** The engine's best move. */
  best: { uci: string; ref: string }
  /** Moves known to solve it: the best move and options nearly as good. */
  answers: string[]
}

/** The reader's side's mistakes, in game order (both sides' when the review takes no side). */
export function puzzlesOf(moves: (MoveReport | undefined)[], perspective: Perspective): Puzzle[] {
  const out: Puzzle[] = []
  for (const move of moves) {
    if (!move || !PUZZLE_CLASSES.has(move.classification)) continue
    if (perspective && move.color !== perspective) continue
    const bestUci = move.best_line_uci?.[0]
    if (!bestUci || bestUci === move.uci) continue
    const options = move.better?.options ?? []
    const top = options.reduce((a, o) => Math.max(a, o.value), -1)
    const answers = [bestUci, ...options.filter(o => o.value >= top - NEAR_BEST).map(o => o.uci)]
    const step = replayLine(move.fen_before, [bestUci])[0]
    if (!step) continue
    out.push({
      ply: move.ply,
      color: move.color,
      fen: move.fen_before,
      played: move.ref + (move.symbol ?? ''),
      playedUci: move.uci,
      classification: move.classification,
      best: { uci: bestUci, ref: refAt(move.ply, step.san) },
      answers: [...new Set(answers)],
    })
  }
  return out
}

/** Whose mistakes the puzzles are, for the button: "your", "Black's", or "the" when both sides made them. */
export function whoseMistakes(puzzles: Puzzle[], perspective: Perspective): string {
  if (perspective) return 'your'
  const sides = new Set(puzzles.map(p => p.color))
  return sides.size === 1 ? (sides.has('white') ? 'White’s' : 'Black’s') : 'the'
}

export interface Attempt {
  uci: string
  ref: string
}

/** What the card says about the current puzzle. */
export type PuzzleStatus =
  | { kind: 'trying'; note?: { kind: 'game'; ref: string } | { kind: 'worse'; ref: string; sentence: string } }
  | { kind: 'checking'; tried: Attempt }
  | { kind: 'solved'; tried: Attempt; best: boolean }
  | { kind: 'shown' }

/** How a puzzle went: found on the first try, found after a wrong try, or the answer was shown. */
export type PuzzleResult = 'first' | 'found' | 'shown'

export interface PracticeState {
  puzzles: Puzzle[]
  at: number
  status: PuzzleStatus
  /** Wrong tries on the current puzzle. */
  wrong: number
  results: PuzzleResult[]
  /** Past the last puzzle: the card shows the score. */
  done: boolean
}

export function startPractice(puzzles: Puzzle[]): PracticeState | null {
  if (!puzzles.length) return null
  return { puzzles, at: 0, status: { kind: 'trying' }, wrong: 0, results: [], done: false }
}

export function attemptOf(puzzle: Puzzle, uci: string): Attempt | null {
  const step = replayLine(puzzle.fen, [uci])[0]
  return step ? { uci, ref: refAt(puzzle.ply, step.san) } : null
}

/** A move played on the board: judged at once when the report knows it, else it waits for the explainer. */
export function tryMove(state: PracticeState, attempt: Attempt): PracticeState {
  const puzzle = state.puzzles[state.at]
  if (attempt.uci === puzzle.playedUci) return { ...state, status: { kind: 'trying', note: { kind: 'game', ref: attempt.ref } }, wrong: state.wrong + 1 }
  if (puzzle.answers.includes(attempt.uci)) return solve(state, attempt, attempt.uci === puzzle.best.uci)
  return { ...state, status: { kind: 'checking', tried: attempt } }
}

/** The explainer's verdict on the move being checked. */
export function checked(state: PracticeState, move: Pick<MoveReport, 'classification' | 'label'>): PracticeState {
  if (state.status.kind !== 'checking') return state
  const tried = state.status.tried
  if (SOLVING.has(move.classification)) return solve(state, tried, move.classification === 'best')
  const sentence = classStyle(move.classification, move.label).sentence
  return { ...state, status: { kind: 'trying', note: { kind: 'worse', ref: tried.ref, sentence } }, wrong: state.wrong + 1 }
}

/** The explainer could not judge the move: let the reader try again without counting it. */
export function uncheckable(state: PracticeState): PracticeState {
  return state.status.kind === 'checking' ? { ...state, status: { kind: 'trying' } } : state
}

function solve(state: PracticeState, tried: Attempt, best: boolean): PracticeState {
  return { ...state, status: { kind: 'solved', tried, best }, results: [...state.results, state.wrong ? 'found' : 'first'] }
}

export function showAnswer(state: PracticeState): PracticeState {
  if (state.status.kind === 'solved' || state.status.kind === 'shown') return state
  return { ...state, status: { kind: 'shown' }, results: [...state.results, 'shown'] }
}

export function nextPuzzle(state: PracticeState): PracticeState {
  const at = state.at + 1
  if (at >= state.puzzles.length) return { ...state, done: true }
  return { ...state, at, status: { kind: 'trying' }, wrong: 0 }
}

/** "You found the better move in 2 of 3 positions, 1 on the first try." */
export function scoreLine(results: PuzzleResult[]): string {
  const found = results.filter(r => r !== 'shown').length
  const first = results.filter(r => r === 'first').length
  const of = results.length
  const base = `You found a better move in ${found} of ${of} position${of === 1 ? '' : 's'}`
  if (!found || !first) return `${base}.`
  if (first === found) return `${base}${found > 1 ? ', all' : ''} on the first try.`
  return `${base}, ${first} on the first try.`
}
