// Just enough PGN handling for the game picker: where each game starts and
// what its headers say. Moves are not parsed; the server does that.

import { eventName, playerName } from './format'

export interface PgnGame {
  index: number // 1-based, as the server's `game` option counts
  text: string
  headers: Record<string, string>
}

const TAG_LINE = /^\s*\[(\w+)\s+"((?:[^"\\]|\\.)*)"\]\s*$/
const MOVE_NUMBER = /\b\d+\./

/** Split a PGN into games. A game starts at a tag line that follows movetext
 * (or opens the text), which for any ordinary export is its `[Event` line:
 * one game per `[Event` tag. A text with moves but no tags is one game, and
 * text without tags or move numbers has none. */
export function splitGames(pgn: string): PgnGame[] {
  const chunks: string[][] = []
  let current: string[] | null = null
  let afterTag = false // the last non-blank line was a tag
  for (const line of pgn.replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const blank = !line.trim()
    const tag = TAG_LINE.test(line)
    if (tag && !afterTag) current = null
    if (!current) {
      if (blank) continue
      current = []
      chunks.push(current)
    }
    current.push(line)
    if (!blank) afterTag = tag
  }
  return chunks
    .filter(chunk => chunk.some(line => TAG_LINE.test(line)) || MOVE_NUMBER.test(chunk.join('\n')))
    .map((chunk, i) => ({ index: i + 1, text: chunk.join('\n').trim(), headers: readHeaders(chunk) }))
}

/** How many games a PGN holds. */
export function countGames(pgn: string): number {
  return splitGames(pgn).length
}

function readHeaders(lines: string[]): Record<string, string> {
  const headers: Record<string, string> = {}
  for (const line of lines) {
    const tag = TAG_LINE.exec(line)
    if (tag) headers[tag[1]] = tag[2].replace(/\\(["\\])/g, '$1')
    else if (line.trim()) break // the header section ends at the first line of moves
  }
  return headers
}

/** The game picker's option: "{i}. {White} – {Black} · {Event or Site} {Year}". */
export function gameLabel(game: PgnGame): string {
  const { headers } = game
  const site = headers.Site?.trim() ?? ''
  const where = eventName(headers) || (site && site !== '?' ? site : '')
  const year = /^\d{4}/.test(headers.Date ?? '') ? headers.Date.slice(0, 4) : ''
  const detail = [where, year].filter(Boolean).join(' ')
  const players = `${game.index}. ${playerName(headers, 'white')} – ${playerName(headers, 'black')}`
  return detail ? `${players} · ${detail}` : players
}
