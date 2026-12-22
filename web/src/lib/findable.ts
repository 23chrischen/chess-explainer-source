// Choosing the "Better was ..." move for the reader's level and style, in the browser.
// Mirrors chess_explainer/findable.py; tests/data/findable_cases.json keeps the two in step.

import type { AdviceStyle, Better, BetterOption, MoveReport, Perspective, PlayerRating } from '../types'
import { POOLS, modelRating, type Pool } from './ratings'

export const STYLES: Record<AdviceStyle, { tol: number; z: number }> = {
  easy: { tol: 0.1, z: 0.2 },
  balanced: { tol: 0.05, z: 0.1 },
  engine: { tol: 0, z: 0 },
}
export const MIN_GAIN = 0.05
/** An easier move is worth recommending once this share find it: a style's z only decides when to look past the
 * engine's move, so "Moves I'd find" never falls back to the engine's move where "Balanced" found an easier one. */
export const ENOUGH = 0.1
export const NAME_STEP_BELOW = 0.25

export const STYLE_OPTIONS: readonly { value: AdviceStyle; label: string; help: string }[] = [
  { value: 'easy', label: 'Moves I’d find', help: 'Gives up a little more for a move players at your level find.' },
  { value: 'balanced', label: 'Balanced', help: 'The engine’s move unless few players at your level would find it.' },
  { value: 'engine', label: 'Engine’s best', help: 'Always the engine’s top move.' },
]

/** "98%", or "<1%" / ">99%" at the edges (as the server writes it). */
export function percent(p: number): string {
  const pct = roundHalfEven(p * 100)
  if (pct < 1) return '<1%'
  if (pct > 99) return '>99%'
  return `${pct}%`
}

function roundHalfEven(value: number): number {
  const floor = Math.floor(value)
  if (Math.abs(value - floor - 0.5) < 1e-9) return floor % 2 === 0 ? floor : floor + 1
  return Math.round(value)
}

const at = (p: Record<string, number>, level: number) => p[String(level)] ?? 0

/** The share of players at `level` who would find the whole plan (its hardest move), and which step that is. */
export function findability(option: BetterOption, level: number): [number, number | null] {
  let worst = at(option.p, level)
  let where: number | null = null
  option.steps.forEach((step, i) => {
    const p = at(step.p, level)
    if (p < worst) {
      worst = p
      where = i
    }
  })
  return [worst, where]
}

const bestOf = (options: BetterOption[]) => options.reduce((a, b) => (b.value > a.value ? b : a))

/** [the move to recommend, whether it is hard to find, a simpler move that still keeps most of the advantage]. */
export function pick(options: BetterOption[], playedValue: number, level: number, style: AdviceStyle): [BetterOption, boolean, BetterOption | null] {
  const best = bestOf(options)
  if (style === 'engine' || best.value < playedValue + MIN_GAIN) return [best, false, null]
  const { tol, z } = STYLES[style]
  if (findability(best, level)[0] >= z) return [best, false, null]
  const good = options.filter(o => o.value >= best.value - tol && o.value >= playedValue + MIN_GAIN)
  const top = good.reduce((a, b) => {
    const [fa, fb] = [findability(a, level)[0], findability(b, level)[0]]
    return fb > fa || (fb === fa && b.value > a.value) ? b : a
  })
  const enough = Math.min(z, ENOUGH)
  if (findability(top, level)[0] >= enough) return [top, false, null]
  const floor = playedValue + Math.max(MIN_GAIN, 0.5 * (best.value - playedValue))
  const simpler = options.filter(o => o !== best && findability(o, level)[0] >= enough && o.value >= floor)
  return [best, true, simpler.length ? bestOf(simpler) : null]
}

/** A template slot such as `{pct}`; text shown to the reader never contains one. */
export const PLACEHOLDER = /\{(\w+)\}/

/** `{players}` is who the share is about; `{level}` (older reports) is the bare band. A slot this page does not know
 * stays, so `applyAdvice` can fall back to the server's own sentence. */
const fill = (template: string, p: number, level: number, players?: string) => {
  const values: Record<string, string> = { pct: percent(p), players: players ?? `players around ${level}`, level: String(level) }
  return template.replace(new RegExp(PLACEHOLDER, 'g'), (slot, name: string) => values[name] ?? slot)
}

/** The "Better was ..." sentences for the reader's level and style; `players` names the players at `level`
 * ("players at your level"). Without `shares` the sentences that only say how many players find a move are left
 * out: the page shows those in the move's findability label instead. */
export function compose(better: Better, level: number, style: AdviceStyle, players?: string, shares = true): string {
  const [chosen, hard, simpler] = pick(better.options, better.played_value, level, style)
  if (style === 'engine') return chosen.text
  const best = bestOf(better.options)
  const parts = [chosen.text]
  const [f, where] = findability(chosen, level)
  if (shares) {
    if (where !== null && (hard || f < NAME_STEP_BELOW)) parts.push(fill(chosen.steps[where].text, f, level, players))
    else if (hard) parts.push(fill(better.hard, f, level, players))
    if (chosen !== best) parts.push(fill(better.engine_hard, findability(best, level)[0], level, players))
  }
  if (simpler) parts.push(simpler.simpler)
  return parts.filter(Boolean).join(' ')
}

/** The levels the options were scored at (Maia's bands). */
export function levelsOf(better: Better): number[] {
  return Object.keys(better.options[0]?.p ?? {})
    .map(Number)
    .sort((a, b) => a - b)
}

export interface AdviceSettings {
  rating: number | null // the reader's, in `pool`; null: the players' own ratings
  pool: Pool
  style: AdviceStyle
}

/** The level a move's advice is for: the reader's rating for their own moves (all moves when neutral), else the
 * mover's, as the server judged it. */
export function adviceLevel(move: MoveReport, settings: AdviceSettings, perspective: Perspective): number | null {
  const better = move.better
  if (!better) return null
  const levels = levelsOf(better)
  const mine = perspective === null || move.color === perspective
  if (settings.rating === null || !mine || !levels.length) return better.level
  const rating = modelRating(settings.rating, settings.pool)
  return levels.reduce((a, b) => (Math.abs(b - rating) < Math.abs(a - rating) ? b : a))
}

/** Who a move's advice is about: "players at your level" once the reader's own rating picks the level, else the
 * server's phrase for the mover (which names a band only when their rating is unknown). */
export function advicePlayers(move: MoveReport, settings: AdviceSettings, perspective: Perspective): string | undefined {
  const better = move.better
  if (!better) return undefined
  const levels = levelsOf(better)
  const mine = perspective === null || move.color === perspective
  if (settings.rating === null || !mine || !levels.length) return better.players || undefined
  const rating = modelRating(settings.rating, settings.pool)
  const level = adviceLevel(move, settings, perspective)
  if (rating < levels[0] - 50) return `players around ${level} (the lowest level modelled)`
  if (rating > levels[levels.length - 1] + 50) return `players around ${level} (the highest level modelled)`
  return 'players at your level'
}

/** "800 chess.com rapid": a rating in the words the reader typed it. */
const ratingName = (rating: number, pool: string | null) =>
  pool && pool !== 'other' ? `${rating} ${POOLS.find(p => p.value === pool)?.label ?? pool}` : String(rating)

/** How a rating maps onto the human model: shown on hover, since the explanations never use that number. */
function modelNote(pool: string | null, model: number, level: number): string {
  const notes = pool && pool !== 'lichess_blitz' && pool !== 'other' ? [`About ${model} on Lichess blitz, the human model’s scale`] : []
  if (model < level - 50) notes.push(`modelled at ${level}, the lowest level the model knows`)
  else if (model > level + 50) notes.push(`modelled at ${level}, the highest level the model knows`)
  return notes.join('; ')
}

/** Whose rating a move's advice was chosen for, as the reader knows it ("your rating (800 chess.com rapid)"), and
 * how it maps onto the model (`detail`). The converted number stays out of the label: it never matches what anyone
 * typed. A band is named only when no rating is known. */
export function adviceFor(
  move: MoveReport,
  settings: AdviceSettings,
  perspective: Perspective,
  ratings?: { white: PlayerRating; black: PlayerRating } | null,
): { label: string; detail: string } {
  const level = adviceLevel(move, settings, perspective) ?? 0
  const mine = perspective === null || move.color === perspective
  const whose = perspective === null ? `${move.color === 'white' ? 'White' : 'Black'}’s rating` : mine ? 'your rating' : 'your opponent’s rating'
  if (settings.rating !== null && mine && move.better && levelsOf(move.better).length) {
    const model = modelRating(settings.rating, settings.pool)
    return { label: `${perspective === null ? 'your rating' : whose} (${ratingName(settings.rating, settings.pool)})`, detail: modelNote(settings.pool, model, level) }
  }
  const r = ratings?.[move.color]
  if (r && r.rating !== null && r.source !== 'default') return { label: `${whose} (${ratingName(r.rating, r.pool)})`, detail: modelNote(r.pool, r.model, r.level) }
  return { label: `players around ${level}`, detail: 'Rating unknown, so this level is assumed' }
}

/** The move as the reader's settings show it: the "Better was ..." sentences, the Better line and its evaluation
 * follow the chosen move, and the engine's move (when another is shown) becomes a playable side line. With
 * `shares: false` (the review page, whose findability label says it) the sentences that only give a share of players
 * are left out. */
export function applyAdvice(move: MoveReport, settings: AdviceSettings, perspective: Perspective, shares = true): MoveReport {
  const better = move.better
  const level = adviceLevel(move, settings, perspective)
  if (!better || level === null || !better.options.length || !move.long.includes(better.text)) return move
  const [chosen] = pick(better.options, better.played_value, level, settings.style)
  const text = compose(better, level, settings.style, advicePlayers(move, settings, perspective), shares)
  // A report newer than this page can carry a slot it cannot fill: the server's sentence is complete.
  if (PLACEHOLDER.test(text)) return move
  const best = bestOf(better.options)
  if (chosen === best && text === better.text) return move
  const shown: MoveReport = { ...move, long: move.long.replace(better.text, text) }
  if (chosen !== best) {
    shown.best_move = chosen.san ?? chosen.ref
    shown.best_line_uci = chosen.line_uci
    shown.best_line_san = undefined
    shown.best_line = chosen.line
    shown.better_eval = chosen.score
    shown.side_lines = [...(move.side_lines ?? []), { fen: move.fen_before, ply: move.ply, uci: best.line_uci }]
  }
  return shown
}
