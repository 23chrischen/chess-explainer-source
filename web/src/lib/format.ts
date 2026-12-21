import type { Classification, GameReport, MoveReport, MoveSkeleton, Perspective, Side } from '../types'
import { classStyle } from './classification'

const MINUS = '−'

/** "+1.23" / "−0.40" / "#3" / "#−2" from White's point of view. */
export function formatEval(cp: number | null | undefined, mate: number | null | undefined): string {
  if (mate !== null && mate !== undefined) {
    if (mate === 0) return '#'
    return mate > 0 ? `#${mate}` : `#${MINUS}${-mate}`
  }
  if (cp === null || cp === undefined) return ''
  const pawns = cp / 100
  if (Math.abs(pawns) < 0.005) return '0.00'
  return (pawns > 0 ? '+' : MINUS) + Math.abs(pawns).toFixed(2)
}

/** The short form used on the eval bar: "0.8", "4.8", "12", "#3". The side
 * that leads is shown by where the label sits, so there is no sign. */
export function formatEvalShort(cp: number | null | undefined, mate: number | null | undefined): string {
  if (mate !== null && mate !== undefined) return mate === 0 ? '#' : `#${Math.abs(mate)}`
  if (cp === null || cp === undefined) return ''
  const tenths = Math.round(Math.abs(cp) / 10) // centipawns to tenths of a pawn, halves rounding up
  return tenths >= 100 ? String(Math.round(tenths / 10)) : (tenths / 10).toFixed(1) // 9.99 reads "10", not "10.0"
}

/** Replace ASCII minus signs in engine strings ("-0.40", "#-2"). */
export function prettyEval(text: string): string {
  return text.replace(/-/g, MINUS)
}

export function evalAfter(move: MoveReport): string {
  return formatEval(move.eval_after_cp, move.eval_after_mate) || prettyEval(move.eval_after)
}

export function evalBefore(move: MoveReport): string {
  if (move.eval_before_cp !== undefined || move.eval_before_mate !== undefined) {
    return formatEval(move.eval_before_cp ?? null, move.eval_before_mate ?? null)
  }
  return prettyEval(move.eval_before)
}

/** The two evals of a move and whether they differ: "+4.83" → "−0.81". */
export function swingParts(move: MoveReport): { before: string; after: string; changed: boolean } {
  const before = evalBefore(move)
  const after = evalAfter(move)
  return { before, after, changed: before !== after }
}

/** "Eval +4.83 → −0.81", or "Eval −0.65" when the move did not change it. */
export function formatSwing(move: MoveReport): string {
  const { before, after, changed } = swingParts(move)
  return changed ? `Eval ${before} → ${after}` : `Eval ${after}`
}

/** The same without the "Eval" word, for rows that already say what it is. */
export function formatSwingShort(move: MoveReport): string {
  const { before, after, changed } = swingParts(move)
  return changed ? `${before} → ${after}` : after
}

/** White's winning chances (0-100) before move `index`, i.e. at ply `index`. */
export function winPercentAtPly(moves: (MoveReport | undefined)[], ply: number): number | undefined {
  if (ply === 0) return moves[0]?.win_percent_before ?? (moves[0] ? 50 : undefined)
  return moves[ply - 1]?.win_percent_after
}

export interface EvalBarData {
  /** White's share of the bar, 0-100; null for the neutral (grey) bar. */
  whitePercent: number | null
  label: string
  leader: Side
}

const NEUTRAL_BAR: EvalBarData = { whitePercent: null, label: '', leader: 'white' }

/** The eval bar for what is on the board (§4.4). In the game it shows the
 * shown move's evaluation (ply 0: the position before move 1); it is neutral
 * for a move not analysed yet and for every preview step except checkmate,
 * which fills the bar for the winner. `end` and `turnColor` describe the
 * previewed position. */
export function evalBarData(
  moves: (MoveReport | undefined)[],
  ply: number,
  preview?: { end?: 'checkmate' | 'stalemate'; turnColor: Side } | null,
): EvalBarData {
  if (preview) {
    if (preview.end !== 'checkmate') return NEUTRAL_BAR
    const leader: Side = preview.turnColor === 'white' ? 'black' : 'white' // the side to move is mated
    return { whitePercent: leader === 'white' ? 100 : 0, label: '#', leader }
  }
  const win = winPercentAtPly(moves, ply)
  if (win === undefined) return NEUTRAL_BAR
  const first = moves[0]
  const label =
    ply === 0
      ? formatEvalShort(first?.eval_before_cp, first?.eval_before_mate)
      : formatEvalShort(moves[ply - 1]?.eval_after_cp, moves[ply - 1]?.eval_after_mate)
  return { whitePercent: win, label, leader: win >= 50 ? 'white' : 'black' }
}

export interface MoverWinChance {
  /** Names the side for screen readers; "Your" when the reader's side moved. */
  who: "White's" | "Black's" | 'Your'
  before: number | null // whole %, null when an older report lacks it
  after: number
}

/** The winning chances of the side that moved, before and after the move.
 * The report stores White's, so Black's is 100 minus it. */
export function moverWinChance(move: MoveReport, perspective: Perspective): MoverWinChance {
  const own = (white: number) => Math.round(move.color === 'white' ? white : 100 - white)
  return {
    who: perspective === move.color ? 'Your' : move.color === 'white' ? "White's" : "Black's",
    before: move.win_percent_before === undefined ? null : own(move.win_percent_before),
    after: own(move.win_percent_after),
  }
}

/** The band's second line: the visible text keeps to "Win chance" so it stays
 * on two lines at 420px; the spoken form names the side. */
export function winChanceText(move: MoveReport, perspective: Perspective): { visible: string; spoken: string } {
  const { who, before, after } = moverWinChance(move, perspective)
  const changed = before !== null && before !== after
  const noun = who === 'Your' ? 'Your win chance' : 'Win chance'
  const values = changed ? `${before}% → ${after}%` : `${after}%`
  const spokenValues = changed ? `${before}% to ${after}%` : `${after}%`
  return {
    visible: `${noun} ${values}`,
    spoken: `${who} win chance ${spokenValues}`,
  }
}

/** The one progress count used everywhere: "move {n} of {N}" in full moves.
 * `n` is the move being analysed (the first one that is not analysed yet). */
export function progressLabel(skeleton: MoveSkeleton[], analysed: number): { n: number; N: number } {
  const last = skeleton[skeleton.length - 1]
  if (!last) return { n: 0, N: 0 }
  const current = skeleton[Math.min(analysed, skeleton.length - 1)]
  return { n: current.move_number, N: last.move_number }
}

/** "40 s" / "2 min": time left, rounded to 5 s (to whole minutes from 90 s).
 * Callers add the words around it: "about 40 s left", "about 2 min away". */
export function formatEta(ms: number): string {
  const seconds = Math.max(0, ms) / 1000
  if (seconds >= 90) return `${Math.round(seconds / 60)} min`
  return `${Math.max(5, Math.round(seconds / 5) * 5)} s`
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
}

/** "Today, 18:47" / "Yesterday" / "2 Oct" / "2 Oct 2025", in local time. */
export function relativeDay(ts: number, now: number = Date.now()): string {
  const then = new Date(ts)
  const today = new Date(now)
  const days = Math.round((startOfDay(today) - startOfDay(then)) / 86_400_000)
  if (days === 0) {
    const hh = String(then.getHours()).padStart(2, '0')
    const mm = String(then.getMinutes()).padStart(2, '0')
    return `Today, ${hh}:${mm}`
  }
  if (days === 1) return 'Yesterday'
  const date = `${then.getDate()} ${MONTHS[then.getMonth()]}`
  return then.getFullYear() === today.getFullYear() ? date : `${date} ${then.getFullYear()}`
}

/** "loses-material" -> "Loses material". */
export function humanTag(tag: string): string {
  const text = tag.replace(/[-_]+/g, ' ').trim()
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function playerName(headers: Record<string, string>, side: Side): string {
  const raw = (side === 'white' ? headers.White : headers.Black)?.trim() ?? ''
  if (!raw || raw === '?' || raw === '??') return side === 'white' ? 'White' : 'Black'
  return raw
}

export function playerElo(headers: Record<string, string>, side: Side): string {
  const elo = (side === 'white' ? headers.WhiteElo : headers.BlackElo)?.trim() ?? ''
  return /^\d+$/.test(elo) ? elo : ''
}

/** "Morphy" from "Paul Morphy" and "Fischer" from "Robert James Fischer"; "Duke Karl" from "Duke Karl / Count Isouard".
 * For short subtitles; a title ("Duke", "Count") stays with the name. */
export function shortPlayerName(name: string): string {
  const first = name.split('/')[0].trim()
  const words = first.split(/\s+/)
  const titled = /^(Duke|Count|Lord|Sir|Dr\.?|Prince|Baron)$/i.test(words[0])
  return words.length >= 2 && !titled ? words[words.length - 1] : first
}

/** "2023.01.05" -> "5 Jan 2023", "1858.??.??" -> "1858", "????.??.??" -> "". */
export function formatPgnDate(date: string | undefined): string {
  if (!date) return ''
  const [y, m, d] = date.split('.')
  if (!y || !/^\d{4}$/.test(y)) return ''
  const month = /^\d\d$/.test(m ?? '') ? MONTHS[Number(m) - 1] : undefined
  if (!month) return y
  return /^\d\d$/.test(d ?? '') ? `${Number(d)} ${month} ${y}` : `${month} ${y}`
}

/** Event name unless it is a placeholder. */
export function eventName(headers: Record<string, string>): string {
  const event = headers.Event?.trim() ?? ''
  return event && event !== '?' ? event : ''
}

/** "1-0" -> "1–0", "1/2-1/2" -> "½–½"; '' when unfinished or unknown. */
export function resultText(result: string | undefined): string {
  switch (result?.trim()) {
    case '1-0':
      return '1–0'
    case '0-1':
      return '0–1'
    case '1/2-1/2':
      return '½–½'
    default:
      return ''
  }
}

/** Like `resultText`, with "Unfinished" for a game without a result. */
export function resultLabel(result: string | undefined): string {
  return resultText(result) || 'Unfinished'
}

/** Top-bar identity: "{White} vs {Black}" and "{Result} · {Opening} ({ECO}) · {Event} · {Date}".
 * Parts that are empty are dropped. */
export function gameIdentity(
  headers: Record<string, string>,
  extra: { opening?: string | null; eco?: string | null } = {},
): { players: string; meta: string } {
  const opening = (extra.opening ?? headers.Opening ?? '').trim()
  const eco = (extra.eco ?? headers.ECO ?? '').trim()
  const openingText = opening && eco ? `${opening} (${eco})` : opening || eco
  const meta = [resultLabel(headers.Result), openingText, eventName(headers), formatPgnDate(headers.Date)]
  return {
    players: `${playerName(headers, 'white')} vs ${playerName(headers, 'black')}`,
    meta: meta.filter(Boolean).join(' · '),
  }
}

export function formatDuration(ms: number): string {
  const seconds = Math.max(0, Math.round(ms / 1000))
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

/** "12...O-O" shown with its engine symbol: "19.Nxf6+??". */
export function refWithSymbol(move: Pick<MoveSkeleton, 'ref'> & { symbol?: string }): string {
  return move.ref + (move.symbol ?? '')
}

/** The class label of a move, "Blunder"; an unknown class keeps the report's own label. */
export function classLabel(move: Pick<MoveReport, 'classification' | 'label'>): string {
  return classStyle(move.classification, move.label).label
}

/** The name a screen reader gets for a move in lists: "19.Nxf6+, Blunder",
 * "24.Rxa8, not analysed yet", "12...O-O, analysing now". */
export function moveAccessibleName(
  skeleton: MoveSkeleton,
  move: MoveReport | undefined,
  analysing = false,
): string {
  if (!move) return `${skeleton.ref}, ${analysing ? 'analysing now' : 'not analysed yet'}`
  return `${move.ref}, ${classLabel(move)}`
}

/** Mistakes tallied for a recent game: both players summed, non-zero only, in
 * the order the list shows them. */
export const TALLY_CLASSES: Classification[] = ['blunder', 'mistake', 'miss', 'inaccuracy']

export function mistakeTallies(report: Pick<GameReport, 'white' | 'black'>): { cls: Classification; count: number }[] {
  return TALLY_CLASSES.map(cls => ({
    cls,
    count: (report.white.counts?.[cls] ?? 0) + (report.black.counts?.[cls] ?? 0),
  })).filter(t => t.count > 0)
}

const PLURALS: Record<Classification, string> = {
  brilliant: 'brilliant moves',
  great: 'great moves',
  best: 'best moves',
  excellent: 'excellent moves',
  good: 'good moves',
  book: 'book moves',
  forced: 'forced moves',
  inaccuracy: 'inaccuracies',
  mistake: 'mistakes',
  miss: 'misses',
  blunder: 'blunders',
}

/** "mistakes", "misses", "best moves": a class as a plural noun. */
export function classPlural(cls: Classification | string): string {
  return (PLURALS as Record<string, string | undefined>)[cls] ?? `${classStyle(cls).label.toLowerCase()}s`
}

/** Screen-reader text for a tally: "2 blunders", "1 inaccuracy". */
export function tallyText(cls: Classification, count: number): string {
  return `${count} ${count === 1 ? classStyle(cls).label.toLowerCase() : classPlural(cls)}`
}

/** "Accuracy 74.3": one decimal; '—' when there is none yet. */
export function formatAccuracy(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : value.toFixed(1)
}
