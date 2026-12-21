// Board look and the shapes drawn on it: arrow brushes, class badges as
// chessground custom SVGs, and the rules for which arrows show (spec §3.3, §4).

import type { DrawBrushes, DrawShape } from '@lichess-org/chessground/draw'
import type { Key } from '@lichess-org/chessground/types'

import type { BoardMark, MoveReport, Side } from '../types'
import { uciSquares, type LineStep } from './chess'
import { classStyle, ICON_PATHS, isError, MATE_STYLE } from './classification'

const PLAN_COLOR = '#6d4bb3'

export const BRUSHES = {
  better: { key: 'better', color: '#006400', opacity: 0.82, lineWidth: 11 }, // success
  punish: { key: 'punish', color: '#aa2d00', opacity: 0.82, lineWidth: 11 }, // coral
  threat: { key: 'threat', color: '#d9a441', opacity: 0.92, lineWidth: 11 }, // mustard
  next: { key: 'next', color: '#1b61c9', opacity: 0.78, lineWidth: 11 }, // link: preview only
  // Plan marks (what the text points at): one violet for arrows, circled targets and shaded squares, thinner
  // and lighter than the engine's arrows so those stay the loudest thing on the board.
  plan: { key: 'plan', color: PLAN_COLOR, opacity: 0.7, lineWidth: 8 },
  target: { key: 'target', color: PLAN_COLOR, opacity: 0.85, lineWidth: 7 },
  // Chessground picks the reader's brush by modifier key: green (none), red (Shift), blue (Alt),
  // yellow (Shift+Alt). Remapped to the palette; none of them is link blue.
  green: { key: 'g', color: '#181d26', opacity: 0.62, lineWidth: 10 },
  red: { key: 'r', color: '#aa2d00', opacity: 0.62, lineWidth: 10 },
  blue: { key: 'b', color: '#006400', opacity: 0.62, lineWidth: 10 },
  yellow: { key: 'y', color: '#d9a441', opacity: 0.62, lineWidth: 10 },
} satisfies Partial<DrawBrushes>

/** Dark squares of the 8x8 board as one SVG path (a8 is light). */
function darkSquaresPath(): string {
  let d = ''
  for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) if ((x + y) % 2 === 1) d += `M${x} ${y}h1v1h-1z`
  return d
}

/** The board's squares as an image: `#e6e8ec` light squares come from the background colour, this adds the dark
 * `#a6aab2` ones. The same URL is `--board-squares` in index.css, which chessground and the mini boards read. */
export const BOARD_SQUARES_URL = `url("data:image/svg+xml,${`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 8' shape-rendering='crispEdges'><path fill='#a6aab2' d='${darkSquaresPath()}'/></svg>`
  .replace(/</g, '%3C')
  .replace(/>/g, '%3E')
  .replace(/#/g, '%23')}")`

// --- badges ----------------------------------------------------------------

interface BadgeLook {
  glyph: string
  icon?: keyof typeof ICON_PATHS
  bg: string
  fg: string
  ring?: { color: string }
}

function lookOf(cls: string): BadgeLook {
  return cls === 'mate' ? MATE_STYLE : classStyle(cls)
}

/** The class badge as the inside of a chessground `customSvg` (§3.3). Chessground lays a 100x100 box over the
 * square's top-left corner, and the badge sits at its top-right, so it overhangs the corner by 4.5% of a square.
 * `cls` may also be 'mate' for the mate disc. */
export function badgeSvg(cls: string): string {
  const look = lookOf(cls)
  const base =
    `<circle cx="83" cy="17" r="21.5" fill="none" stroke="rgba(24,29,38,0.18)" stroke-width="1"/>` +
    `<circle cx="83" cy="17" r="21" fill="#ffffff"/>` +
    `<circle cx="83" cy="17" r="18" fill="${look.bg}"/>`
  const ring = look.ring ? `<circle cx="83" cy="17" r="16.5" fill="none" stroke="${look.ring.color}" stroke-width="3"/>` : ''
  let glyph: string
  if (look.icon) {
    glyph = `<g transform="translate(72 6) scale(0.9167)">${ICON_PATHS[look.icon](look.fg)}</g>`
  } else {
    const two = look.glyph.length > 1
    glyph =
      `<text x="83" y="17.5" text-anchor="middle" dominant-baseline="central" font-family="Inter Variable, Inter, sans-serif" ` +
      `font-weight="700" font-size="${two ? 20 : 24}" letter-spacing="${two ? -1 : 0}" fill="${look.fg}">${look.glyph}</text>`
  }
  return base + ring + glyph
}

/** The `#` disc that goes on a mated king. */
export function mateSvg(): string {
  return badgeSvg('mate')
}

// --- shapes ----------------------------------------------------------------

const FILES = 'abcdefgh'

/** Square of `color`'s king in a FEN, if it has one. */
export function kingSquare(fen: string, color: Side): Key | undefined {
  const king = color === 'white' ? 'K' : 'k'
  const rows = fen.split(' ')[0].split('/')
  for (let r = 0; r < rows.length; r++) {
    let file = 0
    for (const ch of rows[r]) {
      if (ch >= '1' && ch <= '8') file += Number(ch)
      else {
        if (ch === king) return `${FILES[file]}${8 - r}` as Key
        file++
      }
    }
  }
  return undefined
}

function sideToMove(fen: string): Side {
  return fen.split(' ')[1] === 'b' ? 'black' : 'white'
}

/** The checkmated king after a move that ended in mate: the side to move in `fen`. */
function matedKing(fen: string): Key | undefined {
  return kingSquare(fen, sideToMove(fen))
}

const badgeShape = (square: Key, cls: string): DrawShape => ({ orig: square, customSvg: { html: badgeSvg(cls) } })
const arrow = (uci: string, brush: keyof typeof BRUSHES): DrawShape => {
  const [orig, dest] = uciSquares(uci)
  return { orig, dest, brush }
}

/** A shaded square (an outpost, a weak square): a tint under the piece. */
function tintSvg(): string {
  return `<rect x="0" y="0" width="100" height="100" fill="${PLAN_COLOR}" opacity="0.3"/>`
}

/** The move's plan marks as chessground shapes, leaving out an arrow the engine arrows already draw. */
export function planShapes(marks: readonly BoardMark[] | undefined, taken: readonly DrawShape[] = []): DrawShape[] {
  const out: DrawShape[] = []
  for (const mark of marks ?? []) {
    const orig = mark.orig as Key
    if (mark.kind === 'arrow' && mark.dest) {
      const dest = mark.dest as Key
      if (taken.some(s => s.orig === orig && s.dest === dest)) continue
      out.push({ orig, dest, brush: 'plan' })
    } else if (mark.kind === 'circle') {
      out.push({ orig, brush: 'target' })
    } else if (mark.kind === 'square') {
      out.push({ orig, customSvg: { html: tintSvg() }, below: true })
    }
  }
  return out
}

export interface BoardShapesInput {
  /** The analysed game move shown on the board. Leave it out at ply 0 and for a pending (not yet analysed) move:
   * those get no shapes at all. Ignored while `preview` is set. */
  move?: MoveReport
  /** The line being previewed, if any: its steps and the index shown (-1 = the position it starts from). */
  preview?: { line: { steps: readonly LineStep[] }; index: number } | null
  /** Automatic arrows on/off (the A key). Badges and the mate disc stay either way. */
  arrowsOn: boolean
  /** The move's plan marks (`move.shapes`) on/off (the P key). */
  plansOn?: boolean
  /** Squares the reader is pointing at in the text: circled, whatever the toggles say. */
  squares?: readonly string[]
}

/** Everything the app draws on the board, for `Board`'s `shapes` (chessground autoShapes), per spec §4.3:
 *
 * - Game, analysed error (inaccuracy / mistake / miss / blunder): a green `better` arrow for the best move
 *   (only when one is set) and a coral `punish` arrow for the opponent's best reply, then the class badge on the
 *   destination square, plus the mate disc when the move mated.
 * - Game, other analysed move: a mustard `threat` arrow when the report has one, and the badge.
 * - Game, ply 0 / pending move: nothing.
 * - Preview: a blue `next` arrow for the line's next step (none at its end), and the mate disc when the step shown
 *   is checkmate. Never a class badge.
 *
 * Arrows come first and only with `arrowsOn`. Chessground draws badges above them. */
export function boardShapes({ move, preview, arrowsOn, plansOn = false, squares = [] }: BoardShapesInput): DrawShape[] {
  const shapes: DrawShape[] = squares.map(sq => ({ orig: sq as Key, brush: 'target' }))

  if (preview) {
    const { steps } = preview.line
    const next = steps[preview.index + 1]
    if (arrowsOn && next) shapes.push(arrow(next.uci, 'next'))
    const step = preview.index >= 0 ? steps[preview.index] : undefined
    if (step?.end === 'checkmate') {
      const king = matedKing(step.fen)
      if (king) shapes.push({ orig: king, customSvg: { html: mateSvg() } })
    }
    return shapes
  }

  if (!move) return shapes

  if (arrowsOn) {
    if (isError(move.classification)) {
      if (move.best_move && move.best_line_uci?.[0]) shapes.push(arrow(move.best_line_uci[0], 'better'))
      if (move.line_uci?.[0]) shapes.push(arrow(move.line_uci[0], 'punish'))
    } else if (move.threat_uci?.[0]) {
      shapes.push(arrow(move.threat_uci[0], 'threat'))
    }
  }
  if (plansOn) shapes.push(...planShapes(move.shapes, shapes))

  shapes.push(badgeShape(uciSquares(move.uci)[1], move.classification))
  if (move.san.endsWith('#')) {
    const king = matedKing(move.fen_after)
    if (king) shapes.push({ orig: king, customSvg: { html: mateSvg() } })
  }
  return shapes
}
