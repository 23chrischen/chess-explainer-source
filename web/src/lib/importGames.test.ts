import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  ImportError,
  cleanPgn,
  fetchChesscomGame,
  fetchChesscomRecent,
  fetchLichessGame,
  fetchLichessRecent,
  parseImportInput,
  sideOf,
} from './importGames'

afterEach(() => vi.unstubAllGlobals())

describe('parseImportInput', () => {
  it.each([
    ['https://lichess.org/q7ZvsdUF', 'q7ZvsdUF'],
    ['lichess.org/q7ZvsdUF/black', 'q7ZvsdUF'],
    ['https://lichess.org/q7ZvsdUFab12', 'q7ZvsdUF'],
    ['https://lichess.org/q7ZvsdUF#32', 'q7ZvsdUF'],
    ['https://lichess.org/game/export/q7ZvsdUF', 'q7ZvsdUF'],
    ['https://lichess.org/embed/game/q7ZvsdUF?theme=auto', 'q7ZvsdUF'],
  ])('reads the Lichess game link %s', (input, id) => {
    expect(parseImportInput(input)).toEqual({ kind: 'game', site: 'lichess', id })
  })

  it.each([
    ['https://www.chess.com/game/live/123456789', 'live'],
    ['chess.com/game/daily/123456', 'daily'],
    ['https://www.chess.com/live/game/123456789', 'live'],
    ['https://www.chess.com/daily/game/123456', 'daily'],
    ['https://www.chess.com/analysis/game/live/123456789?tab=review', 'live'],
    ['https://www.chess.com/game/123456789', null],
    ['https://www.chess.com/live#g=123456789', 'live'],
  ])('reads the Chess.com game link %s', (input, type) => {
    expect(parseImportInput(input)).toMatchObject({ kind: 'game', site: 'chesscom', type })
  })

  it('reads usernames, bare or from profile links', () => {
    expect(parseImportInput(' DrNykterstein ')).toEqual({ kind: 'user', site: null, name: 'DrNykterstein' })
    expect(parseImportInput('https://lichess.org/@/thibault')).toEqual({ kind: 'user', site: 'lichess', name: 'thibault' })
    expect(parseImportInput('https://www.chess.com/member/hikaru')).toEqual({ kind: 'user', site: 'chesscom', name: 'hikaru' })
  })

  it('rejects other pages and text', () => {
    expect(parseImportInput('https://lichess.org/training')).toBeNull()
    expect(parseImportInput('https://lichess.org/')).toBeNull()
    expect(parseImportInput('https://example.com/q7ZvsdUF')).toBeNull()
    expect(parseImportInput('1. e4 e5 2. Nf3')).toBeNull()
    expect(parseImportInput('12345')).toBeNull()
    expect(parseImportInput('')).toBeNull()
  })
})

describe('cleanPgn', () => {
  it('drops clock and eval comments and keeps the rest', () => {
    const pgn = '[White "a"]\n\n1. e4 {[%clk 0:09:58.1]} 1... e5 {[%clk 0:09:57]} 2. Nf3 { A real note } 1-0'
    expect(cleanPgn(pgn)).toBe('[White "a"]\n\n1. e4 1... e5 2. Nf3 { A real note } 1-0')
  })
})

type Route = [RegExp, () => Response | Promise<Response>]

function routes(...table: Route[]) {
  const fn = vi.fn(async (url: string) => {
    const hit = table.find(([re]) => re.test(url))
    if (!hit) throw new TypeError('Failed to fetch') // what a CORS refusal looks like
    return hit[1]()
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
const LICHESS_PGN = '[Event "Rated blitz game"]\n[White "alice"]\n[Black "bob"]\n[Result "0-1"]\n[WhiteElo "1500"]\n[BlackElo "1620"]\n\n1. e4 e5 0-1\n'

describe('Lichess', () => {
  it('fetches one game as PGN', async () => {
    const fetch = routes([/lichess\.org\/game\/export\/abcdefgh/, () => new Response(LICHESS_PGN)])
    const game = await fetchLichessGame('abcdefgh')
    expect(fetch.mock.calls[0][0]).toContain('clocks=false')
    expect(game).toMatchObject({ white: { name: 'alice', rating: 1500 }, black: { name: 'bob', rating: 1620 }, result: '0-1', speed: 'blitz' })
    expect(sideOf(game, 'BOB')).toBe('black')
  })

  it('refuses variants and explains missing games and rate limits', async () => {
    routes([/export\/variant1/, () => new Response('[Variant "Crazyhouse"]\n\n1. e4 *')], [/export\/missing1/, () => new Response('', { status: 404 })], [/export\/busy0001/, () => new Response('', { status: 429 })])
    await expect(fetchLichessGame('variant1')).rejects.toThrow('Crazyhouse')
    await expect(fetchLichessGame('missing1')).rejects.toThrow('no game at that link')
    await expect(fetchLichessGame('busy0001')).rejects.toThrow('wait a minute')
  })

  it('lists recent standard games and counts the hidden ones', async () => {
    const row = (id: string, variant: string) =>
      JSON.stringify({ id, variant, speed: 'rapid', status: 'mate', lastMoveAt: 1, players: { white: { user: { name: 'alice' }, rating: 1500 }, black: { aiLevel: 3 } }, pgn: LICHESS_PGN })
    routes([/api\/games\/user\/alice/, () => new Response([row('a1', 'standard'), row('a2', 'chess960'), row('a3', 'standard')].join('\n') + '\n')])
    const recent = await fetchLichessRecent('alice')
    expect(recent.hidden).toBe(1)
    expect(recent.games.map(g => g.url)).toEqual(['https://lichess.org/a1', 'https://lichess.org/a3'])
    expect(recent.games[0].black.name).toBe('Stockfish level 3')
  })

  it('says when there is no such player, and when the site cannot be reached', async () => {
    routes([/api\/games\/user\/nobody/, () => new Response('', { status: 404 })])
    await expect(fetchLichessRecent('nobody')).rejects.toThrow('No Lichess player named “nobody”')
    await expect(fetchLichessRecent('blocked')).rejects.toThrow("Couldn't reach Lichess")
  })
})

const ccGame = (id: number, end: number, extra: object = {}) => ({
  url: `https://www.chess.com/game/live/${id}`,
  pgn: `[White "Me"]\n[Black "You"]\n[Result "1-0"]\n\n1. e4 {[%clk 0:09:58]} 1... e5 1-0`,
  end_time: end,
  time_class: 'rapid',
  rules: 'chess',
  white: { username: 'Me', rating: 1400 },
  black: { username: 'You', rating: 1450 },
  ...extra,
})
const ARCHIVES = { archives: ['https://api.chess.com/pub/player/me/games/2026/09', 'https://api.chess.com/pub/player/me/games/2026/10'] }

describe('Chess.com', () => {
  it('lists recent games newest first, from the latest months, without variants', async () => {
    routes(
      [/player\/me\/games\/archives$/, () => json(ARCHIVES)],
      [/games\/2026\/10$/, () => json({ games: [ccGame(1, 100), ccGame(2, 300), ccGame(3, 200, { rules: 'chess960' })] })],
      [/games\/2026\/09$/, () => json({ games: [ccGame(0, 50)] })],
    )
    const recent = await fetchChesscomRecent('Me')
    expect(recent.games.map(g => g.url.split('/').pop())).toEqual(['2', '1', '0'])
    expect(recent.hidden).toBe(1)
    expect(recent.games[0].pgn).not.toContain('%clk')
    expect(recent.games[0]).toMatchObject({ white: { name: 'Me', rating: 1400 }, endedAt: 300_000, speed: 'rapid' })
  })

  it('finds a linked game in the given player’s months, newest first', async () => {
    const fetch = routes(
      [/player\/me\/games\/archives$/, () => json(ARCHIVES)],
      [/games\/2026\/10$/, () => json({ games: [ccGame(1, 100)] })],
      [/games\/2026\/09$/, () => json({ games: [ccGame(77, 50)] })],
    )
    const game = await fetchChesscomGame('77', 'live', 'Me')
    expect(game.url).toBe('https://www.chess.com/game/live/77')
    expect(fetch.mock.calls.map(c => c[0])).not.toContainEqual(expect.stringContaining('callback'))
  })

  it('says so when the player has no such game', async () => {
    routes([/player\/me\/games\/archives$/, () => json(ARCHIVES)], [/games\/2026\/\d\d$/, () => json({ games: [] })])
    const err = await fetchChesscomGame('77', 'live', 'Me').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ImportError)
    expect((err as ImportError).needsUsername).toBe(true)
  })

  it('opens a link without a username when the per-game endpoint answers', async () => {
    routes(
      [/callback\/live\/game\/77$/, () => json({ game: { pgnHeaders: { White: 'Me', Black: 'You', Date: '2026.09.30' } } })],
      [/player\/me\/games\/2026\/09$/, () => json({ games: [] })],
      [/player\/me\/games\/2026\/10$/, () => json({ games: [ccGame(77, 50)] })],
    )
    expect((await fetchChesscomGame('77', 'live')).url).toBe('https://www.chess.com/game/live/77')
  })

  it('asks for a username when the browser cannot read the per-game endpoint', async () => {
    routes() // every request refused, as a CORS failure is
    const err = await fetchChesscomGame('77', 'live').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ImportError)
    expect((err as ImportError).needsUsername).toBe(true)
    expect((err as Error).message).toContain('username')
  })
})
