// The JSON report written by `chess-explainer game.pgn -f json` and streamed
// by `chess-explainer serve` (see chess_explainer/report.py).

export type Classification =
  | 'brilliant'
  | 'great'
  | 'best'
  | 'excellent'
  | 'good'
  | 'book'
  | 'forced'
  | 'inaccuracy'
  | 'mistake'
  | 'miss'
  | 'blunder'

export type Side = 'white' | 'black'

/** Whose point of view the explanations take: a side, or neutral (null). */
export type Perspective = 'white' | 'black' | null

/** What is known about a move before it has been analysed. */
export interface MoveSkeleton {
  ply: number // 1-based
  move_number: number
  color: Side
  san: string
  uci: string
  ref: string // "12.Nf3" / "12...Nf6"
  fen_before: string
  fen_after: string
}

export interface MoveReport extends MoveSkeleton {
  classification: Classification
  label: string
  symbol: string
  eval_before: string // White's POV: "+0.45", "#3", "#-2"
  eval_after: string
  eval_after_cp: number | null
  eval_after_mate: number | null
  win_percent_after: number // White's winning chances, 0-100
  expected_loss: number
  accuracy: number
  best_move: string // SAN, only when the move played was not the best
  best_line: string
  line: string
  short: string
  long: string
  tags: string[]
  opening: string
  best_line_uci: string[] // from fen_before
  line_uci: string[] // from fen_after
  // Added for viewers; older reports may lack them.
  eval_before_cp?: number | null
  eval_before_mate?: number | null
  win_percent_before?: number
  best_line_san?: string[]
  line_san?: string[]
  threat_uci?: string[] // from fen_after, as if the opponent passed
  threat_san?: string[]
  human_line?: string // the line people at human_level would play, when nearly as good as the engine's
  human_line_uci?: string[]
  human_note?: string
  played_probability?: number // share of players at human_level who would play this move
  side_lines?: { fen: string; ply: number; uci: string[] }[] // lines quoted in the text, from their own position
  better?: Better | null // the findable alternatives behind "Better was ..." (with a human model; errors only)
  better_eval?: string // set by the viewer: the evaluation after the "Better" move it shows, when not the engine's
  shapes?: BoardMark[] // what the text points at, on the board after the move (plan marks)
}

/** One plan mark: an arrow (orig to dest), a circled target, or a shaded square (an outpost). */
export interface BoardMark {
  kind: 'arrow' | 'circle' | 'square'
  orig: string
  dest?: string
  role: 'plan' | 'target' | 'outpost'
}

/** One more move a recommended plan needs, after the opponent's best defence (`after`). */
export interface BetterStep {
  ref: string
  after: string
  uci: string
  p: Record<string, number> // level -> share of players at that level who would play it
  text: string // with {pct} and {level} placeholders
}

/** A candidate for "Better was ..." (see chess_explainer/findable.py). */
export interface BetterOption {
  uci: string
  ref: string
  value: number // the mover's expected score after it
  engine: boolean // the engine's top move
  p: Record<string, number>
  san?: string
  score?: string // White's POV, like eval_before
  steps: BetterStep[]
  line_uci: string[] // from fen_before
  line: string
  text: string
  simpler: string
}

export interface Better {
  played_value: number
  level: number // the band the server's text was written for
  style: AdviceStyle
  text: string // the sentences as they appear in `long`
  options: BetterOption[]
  engine_hard: string
  hard: string
  players?: string // who the server's text is about, "players at your level" (absent in older reports)
}

/** How much value to give up for a move the player could find. */
export type AdviceStyle = 'easy' | 'balanced' | 'engine'

export interface PlayerSummary {
  name: string
  color: Side
  accuracy: number | null
  acpl: number | null
  counts: Record<Classification, number>
}

export interface GameReport {
  headers: Record<string, string>
  opening: string | null
  eco: string | null
  engine: string
  depth: string
  white: PlayerSummary
  black: PlayerSummary
  moves: MoveReport[]
  key_moments: number[] // indices into moves
  summary: string
  ending: string
  capped_searches?: number
  human_level?: number | null // rating band of the human model, when one was used (the reader's side's)
  ratings?: { white: PlayerRating; black: PlayerRating } | null // per side, when the human model is set per player
  human_model?: string // "maia3" or "maia1"; absent in older reports
  headline?: string // one sentence: what kind of game it was (also opens the summary)
  story_shape?: string // e.g. "comeback", "miniature", "missed-win"
  lesson?: string // for the reader (when written for one player): the one move to take away
  plans?: PlanAim[] // pawns a side's play kept aiming at (the summary tells the longest two)
}

/** A pawn one side's play kept aiming at for a stretch of the game, and what became of it. */
export interface PlanAim {
  side: Side
  square: string
  from_ply: number
  to_ply: number
  since_move: number
  outcome: 'taken' | 'moved' | 'standing'
  outcome_ply: number | null
}

// --- Server API (chess_explainer/server.py) --------------------------------

export interface ServerStatus {
  ok: boolean
  engine?: string
  settings?: string
  workers?: number
  version?: string
  error?: string
  /** A server run for other people (`--public`): games are sent to it. */
  hosted?: boolean
  /** The longest game it analyses, in half-moves (hosted servers only). */
  max_plies?: number
  /** Installed human-model (Maia) bands; present when the server can tune explanations to a rating. */
  human_levels?: number[]
  /** Which human model: "maia3" (AGPL-3, so the page links its source) or "maia1". */
  human_model?: string
}

/** One side's rating as the server used it (`GameReport.ratings`). */
export interface PlayerRating {
  rating: number | null // as given; null when unknown and the default was used
  pool: string | null // e.g. "chesscom_rapid"
  model: number // on the human model's scale (Lichess blitz)
  source: 'request' | 'pgn' | 'default'
  level: number // the Maia band used for this side's moves
}

export type StreamEvent =
  | {
      type: 'start'
      headers: Record<string, string>
      total: number
      engine: string
      settings: string
      moves: MoveSkeleton[]
    }
  | { type: 'queued' }
  | { type: 'move'; move: MoveReport }
  | { type: 'report'; report: GameReport }
  | { type: 'error'; message: string }
