// The findability label in a move's class band ("Better 6...Qg5 · found by 11%") and the panel it opens: how many
// players at the reader's level find the better move, at each rating, and where the numbers come from.

import { isError } from './classification'
import { adviceLevel, advicePlayers, applyAdvice, findability, levelsOf, percent, pick, type AdviceSettings } from './findable'
import type { BetterOption, MoveReport, Perspective } from '../types'

/** A share this high for the move played makes it a common slip (the server's own rule, explain.py). */
export const SLIP_AT = 0.35
/** Below this share the better move is "hard to find" (the ladder's Balanced bar). */
export const HARD_BELOW = 0.1
/** The ratings the panel's bars show, when the report has the whole grid; the reader's own level is added. */
export const CURVE_LEVELS = [1000, 1500, 1800, 2100]

export interface FindChip {
  kind: 'better' | 'slip' | 'find'
  /** "Better 6...Qg5", "Common slip", "Hard find": which move the label is about comes first. */
  label: string
  /** "found by 11%", "hard to find, 6%", "45% play 9...d5". */
  detail: string
  /** The panel's sentence: "11% of players at your level find 6...Qg5." */
  title: string
  /** The share at each rating, lowest first, and the level the advice is for; empty without the grid. */
  curve: { level: number; p: number }[]
  level: number | null
  /** The engine's own move, when the label names another one. */
  engine: { ref: string; p: number } | null
}

const bestOf = (options: BetterOption[]) => options.reduce((a, b) => (b.value > a.value ? b : a))

/** Who a share is about, as the explanations say it. */
function playersFor(move: MoveReport, settings: AdviceSettings, perspective: Perspective): string {
  const named = advicePlayers(move, settings, perspective)
  if (named) return named
  if (move.better) return `players around ${adviceLevel(move, settings, perspective) ?? move.better.level}`
  if (perspective === null) return `players at ${move.color === 'white' ? 'White' : 'Black'}’s level`
  return move.color === perspective ? 'players at your level' : 'players at your opponent’s level'
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

/** The label for a move, or null when there is nothing human to say. One label per move, the first that applies:
 * a common slip (about the move played), the better move and how many find it, a hard find (a good move played). */
export function findChip(move: MoveReport, settings: AdviceSettings, perspective: Perspective): FindChip | null {
  const players = playersFor(move, settings, perspective)
  const played = move.played_probability

  if (isError(move.classification) && played !== undefined && played !== null && played >= SLIP_AT) {
    return {
      kind: 'slip',
      label: 'Common slip',
      detail: `${percent(played)} play ${move.ref}`,
      title: `${capital(percent(played))} of ${players} play ${move.ref} here.`,
      curve: [],
      level: null,
      engine: null,
    }
  }

  const better = move.better
  const level = adviceLevel(move, settings, perspective)
  if (better && better.options.length && level !== null) {
    const [chosen] = pick(better.options, better.played_value, level, settings.style)
    const [f, where] = findability(chosen, level)
    const best = bestOf(better.options)
    const what = where === null ? chosen.ref : `${chosen.ref} and then ${chosen.steps[where].ref}`
    const levels = levelsOf(better)
    const shown = levels.length > 3 ? [...new Set([...CURVE_LEVELS.filter(l => levels.includes(l)), level])].sort((a, b) => a - b) : levels
    return {
      kind: 'better',
      label: `Better ${chosen.ref}`,
      detail: f < HARD_BELOW ? `hard to find, ${percent(f)}` : `found by ${percent(f)}`,
      title: `${capital(percent(f))} of ${players} find ${what}.`,
      curve: shown.map(l => ({ level: l, p: findability(chosen, l)[0] })),
      level,
      engine: chosen === best ? null : { ref: best.ref, p: findability(best, level)[0] },
    }
  }

  if (move.tags.includes('hard-find') && played !== undefined && played !== null) {
    // The explanation gives no share for a mating check or capture (the model's numbers for rare tactics are
    // unverified): it says "Few ... would find", and so does the label.
    const few = move.long.includes(`Few ${players} would find`) || /\bFew [^.]* would find /.test(move.long)
    return {
      kind: 'find',
      label: 'Hard find',
      detail: few ? 'few find it' : `found by ${percent(played)}`,
      title: few ? `Few ${players} find ${move.ref}.` : `Only ${percent(played)} of ${players} find ${move.ref}.`,
      curve: [],
      level: null,
      engine: null,
    }
  }
  return null
}

/** The tags the label already says, left out of the tag chips below the text. */
export const SAID_BY_CHIP = new Set(['findable', 'hard-find'])

const PCT = /(?:<1|>99|\d{1,3})% of /g

/** The explanation without its "45% of players at your level would play 9...d5 here, so this is a common slip."
 * sentence, which the label says instead. */
export function withoutSlipSentence(long: string, ref: string): string {
  const tail = `would play ${ref} here, so this is a common slip.`
  const end = long.indexOf(tail)
  if (end < 0) return long
  let start = -1
  for (const m of long.slice(0, end).matchAll(PCT)) start = m.index ?? start
  if (start < 0) return long
  return (long.slice(0, start) + long.slice(end + tail.length)).replace(/\s{2,}/g, ' ').trim()
}

/** A move as the review page shows it: the reader's advice applied, and the sentences that only give a share of
 * players left out where the findability label says it instead. */
export function shownMove(move: MoveReport, settings: AdviceSettings, perspective: Perspective): MoveReport {
  const shown = applyAdvice(move, settings, perspective, false)
  if (findChip(shown, settings, perspective)?.kind !== 'slip') return shown
  const long = withoutSlipSentence(shown.long, shown.ref)
  return long === shown.long ? shown : { ...shown, long }
}
