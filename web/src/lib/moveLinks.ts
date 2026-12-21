// Turn move references in explanation text ("Taking it with 20...Qxe7
// 21.Qxh7# leads to mate") into lines that can be played on the board.
//
// A reference is a run of moves in standard notation starting with a move
// number. To play it we need the position it starts from, which the text
// doesn't say: it can be the game itself, the engine's better line, the
// expected reply, or the threat (the mover moving twice). We try those
// positions in order and keep the first where every move is legal and
// written exactly as the text writes it (including + and #).

import { Chess } from 'chessops/chess'
import { makeFen, parseFen } from 'chessops/fen'
import { makeSan, parseSan } from 'chessops/san'
import { makeUci } from 'chessops/util'

import type { MoveReport, MoveSkeleton } from '../types'
import { passTurn, replayLine, uciSquares, type LineStep } from './chess'

const SAN = String.raw`(?:O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h](?:x[a-h])?[1-8](?:=[QRBN])?)[+#]?`
const NUMBERED = new RegExp(String.raw`(\d{1,3})(\.(?:\.\.|…)?)\s?(${SAN})([?!]{1,2})?`, 'y')
const BARE = new RegExp(String.raw`(${SAN})([?!]{1,2})?`, 'y')
const START = /\d{1,3}\.(?:\.\.|…)?\s?(?:O-O|[KQRBNa-h])/g

export interface MoveToken {
  text: string // as written, e.g. "21.Qxh7#" or "Kxg7"
  san: string // "Qxh7#"
  ply: number // 1-based ply of the move in game numbering
  start: number // offsets in the source text
  end: number
}

export type Segment = { kind: 'text'; text: string } | { kind: 'moves'; tokens: MoveToken[] }

/** Split text into plain text and runs of moves. A run continues with
 * further numbered moves ("21.Qxh7#") or, after a White move, Black's reply
 * without a number ("21.Qxg7+ Kxg7"), each separated by one space. */
export function splitMoves(text: string): Segment[] {
  const segments: Segment[] = []
  let last = 0
  START.lastIndex = 0
  let found: RegExpExecArray | null
  while ((found = START.exec(text))) {
    const at = found.index
    if (at > 0 && /[\w.]/.test(text[at - 1])) continue // part of a longer word/number
    const tokens = readRun(text, at)
    if (!tokens.length) continue
    if (at > last) segments.push({ kind: 'text', text: text.slice(last, at) })
    segments.push({ kind: 'moves', tokens })
    last = tokens[tokens.length - 1].end
    START.lastIndex = last
  }
  if (last < text.length) segments.push({ kind: 'text', text: text.slice(last) })
  return segments
}

function readRun(text: string, at: number): MoveToken[] {
  const tokens: MoveToken[] = []
  let pos = at
  for (;;) {
    const prev = tokens[tokens.length - 1]
    NUMBERED.lastIndex = pos
    const numbered = NUMBERED.exec(text)
    let token: MoveToken | null = null
    if (numbered) {
      const number = Number(numbered[1])
      const black = numbered[2].length > 1
      const ply = 2 * (number - 1) + (black ? 2 : 1)
      if (!prev || ply === prev.ply + 1) {
        token = { text: numbered[0], san: numbered[3], ply, start: pos, end: pos + numbered[0].length }
      }
    } else if (prev && prev.ply % 2 === 1) {
      BARE.lastIndex = pos
      const bare = BARE.exec(text)
      if (bare) token = { text: bare[0], san: bare[1], ply: prev.ply + 1, start: pos, end: pos + bare[0].length }
    }
    if (!token || !endsWord(text, token.end)) break
    tokens.push(token)
    if (text[token.end] !== ' ') break
    pos = token.end + 1
  }
  return tokens
}

function endsWord(text: string, end: number): boolean {
  return end >= text.length || !/[\w=]/.test(text[end])
}

// ---------------------------------------------------------------------------

/** Where a line comes from, for labelling it ("Threat · what 20.Ng5 threatens"). */
export type LineKind =
  | 'better' // the engine's better move instead of the one played
  | 'alternative' // another move instead of the one played
  | 'reply' // the expected reply to the move (a refutation when the move was an error)
  | 'threat' // what the move threatens (the mover moving again)
  | 'faced-threat' // what the opponent was threatening before the move
  | 'line' // a line from a position after `anchor`
  | 'game' // moves actually played in the game
  | 'explore' // moves the reader played on the board

export interface ResolvedLine {
  startFen: string
  startPly: number // ply of the first move of the line
  steps: LineStep[]
  /** True when every move is the move actually played in the game. */
  inGame: boolean
  kind: LineKind
  /** The move the label refers to: "19.Nxf6+" in "Better line · instead of
   * 19.Nxf6+"; '' for lines from the starting position. */
  anchor: string
  /** For the reader's own line ('explore') branched off a line that doesn't start from the game (a threat): that
   * line's kind, whose label it keeps. */
  base?: LineKind
}

export interface LinkContext {
  skeleton: MoveSkeleton[] // the game's moves
  current?: MoveReport // the move whose explanation contains the text
  previous?: MoveReport // the move before it (whose threat the current move faced)
}

/** Where the previous run of moves in the same text ended: the next run
 * often continues from there ("9.g3 ... after 9...Qxb5"), or shows what that
 * position threatens ("allows 12.h4, which threatens 13.hxg5"). */
interface ChainEnd {
  fen: string
  ply: number // ply of the last move played
  ref: string // that move, numbered ("9.g3")
}

interface Candidate {
  fen: string
  san?: string // the move a known line plays here, if any
  kind: LineKind
  anchor: string
}

/** "19.Nxf6+" / "19...Qxf6" for a move at a 1-based ply. */
export function refAt(ply: number, san: string): string {
  const number = Math.ceil(ply / 2)
  return ply % 2 ? `${number}.${san}` : `${number}...${san}`
}

/** Find where a run of moves starts and replay it. Returns null when no
 * known position makes every move legal (the text is then left as text). */
export function resolveLine(tokens: MoveToken[], ctx: LinkContext, chain?: ChainEnd): ResolvedLine | null {
  if (!tokens.length) return null
  const ply = tokens[0].ply
  const sans = tokens.map(t => t.san)
  const candidates = candidatesAt(ply, ctx)
  const chained: Candidate[] = []
  if (chain && ply === chain.ply + 1) chained.push({ fen: chain.fen, kind: 'line', anchor: chain.ref })
  if (chain && ply === chain.ply + 2) chained.push({ fen: passTurn(chain.fen), kind: 'threat', anchor: chain.ref })
  // Prefer a position where a known line plays exactly this first move, then
  // one that continues the text's previous line, then the rest.
  const ordered = [
    ...candidates.filter(c => c.san === sans[0]),
    ...chained,
    ...candidates.filter(c => c.san !== sans[0]),
  ]
  const tried = new Set<string>()
  for (const candidate of ordered) {
    if (tried.has(candidate.fen)) continue
    tried.add(candidate.fen)
    const steps = playSans(candidate.fen, sans)
    if (steps) {
      const inGame = gamePrefix(candidate.fen, ply, steps, ctx.skeleton) === steps.length
      // The anchor is read from the text, so drop the "?" / "!" it may carry.
      if (inGame) return { startFen: candidate.fen, startPly: ply, steps, inGame, kind: 'game', anchor: tokens[0].text.replace(/[?!]+$/, '') }
      return { startFen: candidate.fen, startPly: ply, steps, inGame, kind: candidate.kind, anchor: candidate.anchor }
    }
  }
  return null
}

function candidatesAt(ply: number, { skeleton, current, previous }: LinkContext): Candidate[] {
  const out: Candidate[] = []
  const lineAt = (fen: string, firstPly: number, ucis: string[] | undefined, kind: LineKind, anchor: string) => {
    if (!ucis?.length || ply < firstPly || ply >= firstPly + ucis.length + 1) return
    const steps = replayLine(fen, ucis)
    const k = ply - firstPly
    if (k > steps.length) return
    out.push({ fen: k === 0 ? fen : steps[k - 1].fen, san: steps[k]?.san, kind, anchor })
  }
  if (current) {
    const ref = current.ref
    // What the explanation talks about: the threat, the expected reply, the better line.
    if (current.threat_uci?.length) lineAt(passTurn(current.fen_after), current.ply + 2, current.threat_uci, 'threat', ref)
    if (ply === current.ply + 2) out.push({ fen: passTurn(current.fen_after), kind: 'threat', anchor: ref })
    lineAt(current.fen_after, current.ply + 1, current.line_uci, 'reply', ref)
    if (ply === current.ply + 1) out.push({ fen: current.fen_after, kind: 'line', anchor: ref })
    lineAt(current.fen_before, current.ply, current.best_line_uci, 'better', ref)
    if (ply === current.ply) out.push({ fen: current.fen_before, kind: 'alternative', anchor: ref })
    // The line people would play (when nearly as good as the engine's), quoted by the human-model note.
    lineAt(current.fen_after, current.ply + 1, current.human_line_uci, 'line', ref)
    // Side lines the text quotes (e.g. the natural reply that fails).
    for (const side of current.side_lines ?? []) lineAt(side.fen, side.ply, side.uci, 'line', ref)
    // What the opponent was threatening before the move.
    const before = previous?.ref ?? ''
    if (previous?.threat_uci?.length) lineAt(passTurn(current.fen_before), current.ply + 1, previous.threat_uci, 'faced-threat', before)
    if (ply === current.ply + 1) out.push({ fen: passTurn(current.fen_before), kind: 'faced-threat', anchor: before })
  }
  const game = skeleton[ply - 1]
  const prevRef = ply >= 2 && skeleton[ply - 2] ? skeleton[ply - 2].ref : ''
  if (game) out.push({ fen: game.fen_before, san: game.san, kind: 'line', anchor: prevRef })
  else if (ply === skeleton.length + 1 && skeleton.length) out.push({ fen: skeleton[skeleton.length - 1].fen_after, kind: 'line', anchor: prevRef })
  return out
}

/** Play SAN moves from `fen`, requiring each to be legal and written the way
 * chess notation writes it in that position (so "Qxh7#" must mate). */
export function playSans(fen: string, sans: string[]): LineStep[] | null {
  const setup = parseFen(fen)
  if (setup.isErr) return null
  const position = Chess.fromSetup(setup.value)
  if (position.isErr) return null
  const pos = position.value
  const steps: LineStep[] = []
  for (const san of sans) {
    const move = parseSan(pos, san)
    if (!move) return null
    const written = makeSan(pos, move)
    if (written !== san) return null
    // Only a king's move can be castling: a rook on e8 taking on a8 must stay e8a8.
    const castles = 'from' in move && pos.board.get(move.from)?.role === 'king'
    const uci = castles ? normaliseCastling(makeUci(move)) : makeUci(move)
    pos.play(move)
    steps.push({
      fen: makeFen(pos.toSetup()),
      uci,
      san: written,
      lastMove: uciSquares(uci),
      check: pos.isCheck(),
      end: pos.isCheckmate() ? 'checkmate' : pos.isStalemate() ? 'stalemate' : undefined,
    })
  }
  return steps
}

/** chessops writes castling as king-takes-rook (e1h1); boards and the
 * report use the king's two-square move (e1g1). */
function normaliseCastling(uci: string): string {
  const castles: Record<string, string> = { e1h1: 'e1g1', e1a1: 'e1c1', e8h8: 'e8g8', e8a8: 'e8c8' }
  return castles[uci] ?? uci
}

/** Resolve every run in a text once (for rendering). */
export type LinkedSegment =
  | { kind: 'text'; text: string }
  | {
      kind: 'moves'
      tokens: MoveToken[]
      line: ResolvedLine | null
      /** The explanation naming its own move ("20.Ng5 threatens ..."): shown
       * as plain text, since the board already shows it. */
      self: boolean
    }

export function linkify(text: string, ctx: LinkContext): LinkedSegment[] {
  let chain: ChainEnd | undefined
  return splitMoves(text).map(seg => {
    if (seg.kind === 'text') return seg
    const line = resolveLine(seg.tokens, ctx, chain)
    if (line) {
      const last = line.steps.length - 1
      chain = { fen: line.steps[last].fen, ply: line.startPly + last, ref: refAt(line.startPly + last, line.steps[last].san) }
    }
    const current = ctx.current
    const self =
      !!line && !!current && line.inGame && line.steps.length === 1 && line.startPly === current.ply
    return { ...seg, line, self }
  })
}

/** How many leading steps of a line start at `startPly` from `startFen` and
 * equal the moves actually played; 0 unless the line starts from the game's
 * own position. */
function gamePrefix(startFen: string, startPly: number, steps: LineStep[], skeleton: MoveSkeleton[]): number {
  if (skeleton[startPly - 1]?.fen_before !== startFen) return 0
  let k = 0
  while (k < steps.length && skeleton[startPly - 1 + k]?.uci === steps[k].uci) k++
  return k
}

/** The number of leading moves of `line` that are the game's own moves. A
 * click on one of them can jump to that ply; the rest only preview. */
export function gamePrefixLength(line: ResolvedLine, skeleton: MoveSkeleton[]): number {
  return gamePrefix(line.startFen, line.startPly, line.steps, skeleton)
}

/** The game's own move at `ply` as a one-move line, played from the position before it (a key moment of the
 * overview shown on the board). */
export function gameMoveLine(skeleton: MoveSkeleton[], ply: number): ResolvedLine | null {
  const move = skeleton[ply - 1]
  if (!move) return null
  return lineFromUcis(move.fen_before, ply, [move.uci], 'game', move.ref, skeleton)
}

/** The game ply that step `index` of `line` shows, when that step is a move the game actually played (so the
 * review can open on it); null for the start position and for moves off the game. */
export function gamePlyOfStep(line: ResolvedLine, index: number, skeleton: MoveSkeleton[]): number | null {
  return index >= 0 && index < gamePrefixLength(line, skeleton) ? line.startPly + index : null
}

/** Build a line from engine moves (the lines table: better line, refutation,
 * threat). Stops at the first illegal move. */
export function lineFromUcis(
  startFen: string,
  startPly: number,
  ucis: string[],
  kind: LineKind,
  anchor: string,
  skeleton: MoveSkeleton[],
): ResolvedLine {
  const steps = replayLine(startFen, ucis)
  const inGame = steps.length > 0 && gamePrefix(startFen, startPly, steps, skeleton) === steps.length
  return { startFen, startPly, steps, inGame, kind, anchor }
}

export interface LineLabel {
  title: string
  lead: string
  anchor: string
  tail: string
}

/** Where a previewed line comes from, as the strip shows it: **Title** · lead
 * **anchor** tail ("Threat · what 20.Ng5 threatens"). `anchor` is '' when the
 * label has none, and `isError` is whether the explained move was an error
 * (a reply is then "Punished by", otherwise "Expected"). */
export function lineLabel(line: ResolvedLine, isError: boolean): LineLabel {
  const anchor = line.anchor
  switch (line.kind) {
    case 'better':
      return { title: 'Better line', lead: 'instead of', anchor, tail: '' }
    case 'alternative':
      return { title: 'Alternative', lead: 'instead of', anchor, tail: '' }
    case 'reply':
      return { title: isError ? 'Punished by' : 'Expected', lead: 'after', anchor, tail: '' }
    case 'threat':
      return { title: 'Threat', lead: 'what', anchor, tail: 'threatens' }
    case 'faced-threat':
      return anchor
        ? { title: 'Threat', lead: 'what', anchor, tail: 'threatened' }
        : { title: 'Threat', lead: 'that had to be met', anchor: '', tail: '' }
    case 'game':
      return { title: 'Game', lead: 'from', anchor, tail: '' }
    case 'line':
      return anchor
        ? { title: 'Line', lead: 'after', anchor, tail: '' }
        : { title: 'Line', lead: 'from the starting position', anchor: '', tail: '' }
    case 'explore':
      if (line.base) return { ...lineLabel({ ...line, kind: line.base, base: undefined }, isError), title: 'Your line' }
      return anchor
        ? { title: 'Your line', lead: 'after', anchor, tail: '' }
        : { title: 'Your line', lead: 'from the starting position', anchor: '', tail: '' }
  }
}

/** The label as one string: "Punished by, after 19.Nxf6+". */
export function lineLabelText(label: LineLabel, separator = ', '): string {
  const detail = [label.lead, label.anchor, label.tail].filter(Boolean).join(' ')
  return detail ? `${label.title}${separator}${detail}` : label.title
}

/** Standard notation for the moves of a line: the first move is numbered
 * ("20...Qxe7"), White's moves always are ("21.Qxh7#"), Black's follow bare
 * ("Kh8"). */
export function lineNotation(startPly: number, steps: Pick<LineStep, 'san'>[]): string[] {
  return steps.map((step, i) => {
    const ply = startPly + i
    return i === 0 || ply % 2 === 1 ? refAt(ply, step.san) : step.san
  })
}

/** Replay the start of a line for display (e.g. "after 20...Qxe7"). */
export function lineAfter(fen: string, ucis: string[]): string {
  const steps = replayLine(fen, ucis)
  return steps.length ? steps[steps.length - 1].fen : fen
}
