// A link that carries the game itself, so whoever opens it gets the same game and move without anything stored on a
// server: #/p/{moves}/{ply}?w=White&b=Black&r=1-0&d=2026.10.08. The moves are packed: each one is its index among the
// position's legal moves (sorted, so both ends agree), in just enough bits for that many moves. A typical 40-move game
// is about 60 characters. It lives in the fragment, which browsers never send to a server.

import { Chess } from 'chessops/chess'
import { parseFen } from 'chessops/fen'
import { makeSan } from 'chessops/san'
import type { NormalMove } from 'chessops/types'
import { makeUci, squareRank } from 'chessops/util'

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
const PROMOTIONS = ['queen', 'rook', 'bishop', 'knight'] as const

/** The headers a link keeps, by their one-letter keys. */
const HEADER_KEYS = { w: 'White', b: 'Black', r: 'Result', d: 'Date', f: 'FEN' } as const
type HeaderKey = keyof typeof HEADER_KEYS

export interface SharedGame {
  /** The moves in standard notation, from `fen`. */
  sans: string[]
  /** The same moves as UCI, castling as the king's two-square move (as the reports write it). */
  ucis: string[]
  fen: string
  headers: Record<string, string>
}

function position(fen: string): Chess | null {
  const setup = parseFen(fen)
  if (setup.isErr) return null
  const pos = Chess.fromSetup(setup.value)
  return pos.isErr ? null : pos.value
}

/** Every legal move, in an order both ends agree on. */
function legalMoves(pos: Chess): NormalMove[] {
  const moves: { uci: string; move: NormalMove }[] = []
  for (const [from, dests] of pos.allDests()) {
    const pawn = pos.board.get(from)?.role === 'pawn'
    for (const to of dests) {
      const last = squareRank(to) === 0 || squareRank(to) === 7
      for (const promotion of pawn && last ? PROMOTIONS : [undefined]) {
        const move: NormalMove = { from, to, promotion }
        moves.push({ uci: makeUci(move), move })
      }
    }
  }
  return moves.sort((a, b) => (a.uci < b.uci ? -1 : a.uci > b.uci ? 1 : 0)).map(m => m.move)
}

const bitsFor = (n: number): number => (n <= 1 ? 0 : Math.ceil(Math.log2(n)))

function toBase64Url(bytes: number[]): string {
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function fromBase64Url(text: string): number[] | null {
  try {
    const binary = atob(text.replace(/-/g, '+').replace(/_/g, '/'))
    return Array.from(binary, c => c.charCodeAt(0))
  } catch {
    return null
  }
}

/** Pack moves written in SAN (as the game's skeleton has them); null if one is not legal where it is played. */
export function packMoves(sans: string[], fen = START_FEN): string | null {
  const pos = position(fen)
  if (!pos || sans.length > 0xffff) return null
  const bits: number[] = []
  for (const san of sans) {
    const moves = legalMoves(pos)
    const index = moves.findIndex(m => makeSan(pos, m) === san)
    if (index < 0) return null
    const width = bitsFor(moves.length)
    for (let i = width - 1; i >= 0; i--) bits.push((index >> i) & 1)
    pos.play(moves[index])
  }
  const bytes = [sans.length >> 8, sans.length & 0xff]
  for (let i = 0; i < bits.length; i += 8) {
    let byte = 0
    for (let k = 0; k < 8; k++) byte = (byte << 1) | (bits[i + k] ?? 0)
    bytes.push(byte)
  }
  return toBase64Url(bytes)
}

const CASTLES: Record<string, string> = { e1h1: 'e1g1', e1a1: 'e1c1', e8h8: 'e8g8', e8a8: 'e8c8' }

/** Unpack moves packed by `packMoves`; null when the text is not a game. */
export function unpackMoves(packed: string, fen = START_FEN): Pick<SharedGame, 'sans' | 'ucis'> | null {
  const bytes = fromBase64Url(packed)
  const pos = position(fen)
  if (!bytes || bytes.length < 2 || !pos) return null
  const count = (bytes[0] << 8) | bytes[1]
  let bit = 16
  const readBits = (width: number): number | null => {
    let value = 0
    for (let i = 0; i < width; i++, bit++) {
      const byte = bytes[bit >> 3]
      if (byte === undefined) return null
      value = (value << 1) | ((byte >> (7 - (bit & 7))) & 1)
    }
    return value
  }
  const sans: string[] = []
  const ucis: string[] = []
  for (let n = 0; n < count; n++) {
    const moves = legalMoves(pos)
    const index = readBits(bitsFor(moves.length))
    const move = index === null ? undefined : moves[index]
    if (!move) return null
    sans.push(makeSan(pos, move))
    const uci = makeUci(move)
    ucis.push(pos.board.get(move.from)?.role === 'king' ? (CASTLES[uci] ?? uci) : uci)
    pos.play(move)
  }
  return { sans, ucis }
}

/** The hash of a link to this game at `ply`, or null when the moves cannot be packed. */
export function shareHash(sans: string[], headers: Record<string, string>, ply: number, fen?: string): string | null {
  const start = fen && fen !== START_FEN ? fen : undefined
  const packed = packMoves(sans, start)
  if (packed === null) return null
  const query = new URLSearchParams()
  for (const [key, name] of Object.entries(HEADER_KEYS) as [HeaderKey, string][]) {
    const value = key === 'f' ? start : headers[name]?.trim()
    if (value && !/^\?/.test(value)) query.set(key, value.slice(0, 80))
  }
  const tail = query.toString()
  return `#/p/${packed}/${ply}${tail ? `?${tail}` : ''}`
}

/** The game in a link's hash ("#/p/…"); null when it is not one or does not decode. */
export function readShareHash(hash: string): (SharedGame & { ply: number }) | null {
  const match = /^#\/p\/([A-Za-z0-9_-]+)(?:\/(\d{1,4}))?\/?(?:\?(.*))?$/.exec(hash)
  if (!match) return null
  const query = new URLSearchParams(match[3] ?? '')
  const headers: Record<string, string> = {}
  for (const [key, name] of Object.entries(HEADER_KEYS) as [HeaderKey, string][]) {
    const value = query.get(key)
    if (value) headers[name] = value
  }
  const fen = headers.FEN ?? START_FEN
  const moves = unpackMoves(match[1], fen)
  if (!moves) return null
  return { ...moves, fen, headers, ply: Math.min(Number(match[2] ?? 0), moves.sans.length) }
}

/** The game as PGN, for analysing it. */
export function sharedPgn(game: SharedGame): string {
  const headers = { ...game.headers }
  if (game.fen !== START_FEN) {
    headers.FEN = game.fen
    headers.SetUp = '1'
  }
  const tags = Object.entries(headers).map(([k, v]) => `[${k} "${v.replace(/["\\]/g, '')}"]`)
  const black = game.fen.split(' ')[1] === 'b'
  const first = Number(game.fen.split(' ')[5] ?? 1) || 1
  const moves = game.sans.map((san, i) => {
    const ply = i + (black ? 1 : 0)
    const number = first + Math.floor(ply / 2)
    if (ply % 2 === 0) return `${number}. ${san}`
    return i === 0 ? `${number}... ${san}` : san
  })
  return `${tags.join('\n')}\n\n${[...moves, headers.Result ?? '*'].join(' ')}\n`
}
