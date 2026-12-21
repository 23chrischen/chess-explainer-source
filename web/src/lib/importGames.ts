// Import a game from Lichess or Chess.com. The reader's browser fetches it
// straight from the other site and the PGN goes into the paste box, so our
// server still sees only the PGN and nothing is stored.
//
// One request at a time throughout: both sites rate-limit by IP, and a 429
// becomes a plain "wait a minute" message, never a retry loop.

export type Site = 'lichess' | 'chesscom'

export const SITE_NAMES: Record<Site, string> = { lichess: 'Lichess', chesscom: 'Chess.com' }

/** What the import box was given. */
export type ImportTarget =
  | { kind: 'game'; site: 'lichess'; id: string }
  | { kind: 'game'; site: 'chesscom'; id: string; type: 'live' | 'daily' | null }
  | { kind: 'user'; site: Site | null; name: string }

/** A game ready for the paste box. */
export interface ImportedGame {
  site: Site
  /** The game's page on its site; doubles as a key. */
  url: string
  pgn: string
  white: { name: string; rating: number | null }
  black: { name: string; rating: number | null }
  /** '1-0', '0-1', '1/2-1/2' or '*'. */
  result: string
  /** When it ended, in ms since 1970; null when the site doesn't say. */
  endedAt: number | null
  /** 'bullet', 'blitz', 'rapid', 'classical', 'daily' or similar, as the site says it. */
  speed: string
}

export interface RecentGames {
  games: ImportedGame[]
  /** Variants and other games the explainer can't review, left out of `games`. */
  hidden: number
}

/** A failure to show the reader as is. `needsUsername`: a Chess.com link that only a username can resolve. */
export class ImportError extends Error {
  readonly needsUsername: boolean
  constructor(message: string, needsUsername = false) {
    super(message)
    this.name = 'ImportError'
    this.needsUsername = needsUsername
  }
}

const USERNAME = /^[A-Za-z0-9][A-Za-z0-9_-]{1,29}$/
const LICHESS_ID = /^[A-Za-z0-9]{8}$/
// Lichess pages whose path is eight letters, like a game id.
const LICHESS_PAGES = new Set(['training', 'practice', 'streamer', 'tutorial', 'analysis', 'insights', 'features', 'calendar', 'download'])

/** Read a game link or a username. Null for anything else (including a link to some other page). */
export function parseImportInput(raw: string): ImportTarget | null {
  const text = raw.trim()
  if (!text) return null
  if (USERNAME.test(text) && !/^\d+$/.test(text)) return { kind: 'user', site: null, name: text }

  let url: URL
  try {
    url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `https://${text}`)
  } catch {
    return null
  }
  const host = url.hostname.toLowerCase().replace(/^(www|m)\./, '')
  const parts = url.pathname.split('/').filter(Boolean)

  if (host === 'lichess.org') {
    if (parts[0] === '@' && parts[1] && USERNAME.test(parts[1])) return { kind: 'user', site: 'lichess', name: parts[1] }
    // /{id}, /{id}/black, /{12-char id} (a player's own link), /game/export/{id}, /embed/game/{id}
    const candidate = parts[0] === 'game' && parts[1] === 'export' ? parts[2] : parts[0] === 'embed' && parts[1] === 'game' ? parts[2] : parts[0]
    const id = candidate && /^[A-Za-z0-9]{12}$/.test(candidate) ? candidate.slice(0, 8) : candidate
    if (id && LICHESS_ID.test(id) && !LICHESS_PAGES.has(id.toLowerCase())) return { kind: 'game', site: 'lichess', id }
    return null
  }

  if (host === 'chess.com') {
    if (parts[0] === 'member' && parts[1] && USERNAME.test(parts[1])) return { kind: 'user', site: 'chesscom', name: parts[1] }
    // /game/live/{n}, /game/daily/{n}, /game/{n}, /live/game/{n}, /daily/game/{n}, /analysis/game/live/{n}, and
    // the old /live#g={n}.
    const path = parts[0] === 'analysis' ? parts.slice(1) : parts
    const id = path.find(p => /^\d{4,}$/.test(p)) ?? /^g=(\d{4,})$/.exec(url.hash.slice(1))?.[1]
    if (!id) return null
    const type = path.includes('daily') ? 'daily' : path.includes('live') || url.hash.startsWith('#g=') ? 'live' : null
    return { kind: 'game', site: 'chesscom', id, type }
  }
  return null
}

// --- fetching -------------------------------------------------------------------

async function get(url: string, site: Site, accept: string, signal?: AbortSignal): Promise<Response> {
  let res: Response
  try {
    res = await fetch(url, { headers: { Accept: accept }, signal })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ImportError(`Couldn't reach ${SITE_NAMES[site]} from your browser. You can still paste the PGN.`)
  }
  if (res.status === 429) throw new ImportError(`${SITE_NAMES[site]} asked us to wait a minute. Try again shortly.`)
  return res
}

function rating(value: unknown): number | null {
  return typeof value === 'number' && value > 0 ? value : null
}

/** Remove clock and eval comments, which the analysis doesn't use. */
export function cleanPgn(pgn: string): string {
  return pgn
    .replace(/\{\s*(?:\[%(?:clk|eval|emt|timestamp)[^\]]*\]\s*)+\}/g, '')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/[ \t]+$/gm, '')
    .trim()
}

function header(pgn: string, tag: string): string | undefined {
  return new RegExp(`^\\[${tag} "([^"]*)"\\]`, 'm').exec(pgn)?.[1]
}

// Lichess -----------------------------------------------------------------------

interface LichessGame {
  id: string
  variant?: string
  speed?: string
  status?: string
  lastMoveAt?: number
  createdAt?: number
  players?: Record<'white' | 'black', { user?: { name?: string }; rating?: number; aiLevel?: number }>
  pgn?: string
}

const LICHESS_ACCEPT = 'application/x-chess-pgn'

function lichessPlayer(game: LichessGame, side: 'white' | 'black') {
  const p = game.players?.[side]
  return { name: p?.user?.name ?? (p?.aiLevel ? `Stockfish level ${p.aiLevel}` : 'Anonymous'), rating: rating(p?.rating) }
}

/** One Lichess game by id, as PGN without clocks or evals. */
export async function fetchLichessGame(id: string, signal?: AbortSignal): Promise<ImportedGame> {
  const res = await get(`https://lichess.org/game/export/${encodeURIComponent(id)}?clocks=false&evals=false&literate=false`, 'lichess', LICHESS_ACCEPT, signal)
  if (res.status === 404) throw new ImportError('Lichess has no game at that link. It may have been deleted; you can still paste the PGN.')
  if (!res.ok) throw new ImportError(`Lichess answered with an error (${res.status}). You can still paste the PGN.`)
  const pgn = cleanPgn(await res.text())
  const variant = header(pgn, 'Variant')
  if (variant && variant !== 'Standard' && variant !== 'From Position')
    throw new ImportError(`That game is ${variant}. Chess Explainer reviews standard chess only.`)
  const n = (tag: string) => {
    const v = Number(header(pgn, tag))
    return v > 0 ? v : null
  }
  return {
    site: 'lichess',
    url: `https://lichess.org/${id}`,
    pgn,
    white: { name: header(pgn, 'White') ?? 'White', rating: n('WhiteElo') },
    black: { name: header(pgn, 'Black') ?? 'Black', rating: n('BlackElo') },
    result: header(pgn, 'Result') ?? '*',
    endedAt: null,
    speed: (header(pgn, 'Event') ?? '').match(/\b(ultraBullet|bullet|blitz|rapid|classical|correspondence)\b/i)?.[1]?.toLowerCase() ?? '',
  }
}

/** A Lichess player's last games (finished, standard chess only), newest first. */
export async function fetchLichessRecent(name: string, max = 20, signal?: AbortSignal): Promise<RecentGames> {
  const query = 'max=' + max + '&pgnInJson=true&clocks=false&evals=false&literate=false&ongoing=false&finished=true&sort=dateDesc'
  const res = await get(`https://lichess.org/api/games/user/${encodeURIComponent(name)}?${query}`, 'lichess', 'application/x-ndjson', signal)
  if (res.status === 404) throw new ImportError(`No Lichess player named “${name}”. Check the spelling, and that Lichess is the right site.`)
  if (!res.ok) throw new ImportError(`Lichess answered with an error (${res.status}). You can still paste the PGN.`)
  const rows = (await res.text())
    .split('\n')
    .filter(line => line.trim())
    .flatMap(line => {
      try {
        return [JSON.parse(line) as LichessGame]
      } catch {
        return []
      }
    })
  const games = rows.filter(g => (g.variant ?? 'standard') === 'standard' && g.pgn && g.status !== 'started' && g.status !== 'created')
  return {
    hidden: rows.length - games.length,
    games: games.map(g => ({
      site: 'lichess' as const,
      url: `https://lichess.org/${g.id}`,
      pgn: cleanPgn(g.pgn!),
      white: lichessPlayer(g, 'white'),
      black: lichessPlayer(g, 'black'),
      result: header(g.pgn!, 'Result') ?? '*',
      endedAt: g.lastMoveAt ?? g.createdAt ?? null,
      speed: g.speed ?? '',
    })),
  }
}

// Chess.com ---------------------------------------------------------------------
//
// The published API has no per-game endpoint, only a player's games by month. So a game link is resolved by
// finding its id in the month lists of one of its players. Chess.com's own site has an unofficial per-game
// endpoint that names the players and date; we try it first, and when the browser can't read it (it is not
// part of the public API and may refuse other sites) we ask for a username instead.

interface ChesscomGame {
  url?: string
  pgn?: string
  end_time?: number
  time_class?: string
  rules?: string
  white?: { username?: string; rating?: number }
  black?: { username?: string; rating?: number }
}

const CHESSCOM_API = 'https://api.chess.com/pub/player'

function chesscomGame(g: ChesscomGame): ImportedGame {
  const pgn = cleanPgn(g.pgn ?? '')
  return {
    site: 'chesscom',
    url: g.url ?? '',
    pgn,
    white: { name: g.white?.username ?? header(pgn, 'White') ?? 'White', rating: rating(g.white?.rating) },
    black: { name: g.black?.username ?? header(pgn, 'Black') ?? 'Black', rating: rating(g.black?.rating) },
    result: header(pgn, 'Result') ?? '*',
    endedAt: g.end_time ? g.end_time * 1000 : null,
    speed: g.time_class ?? '',
  }
}

async function chesscomJson<T>(url: string, name: string, signal?: AbortSignal): Promise<T> {
  const res = await get(url, 'chesscom', 'application/json', signal)
  if (res.status === 404) throw new ImportError(`No Chess.com player named “${name}”. Check the spelling, and that Chess.com is the right site.`)
  if (!res.ok) throw new ImportError(`Chess.com answered with an error (${res.status}). You can still paste the PGN.`)
  return (await res.json()) as T
}

/** A player's monthly archive URLs, newest first. */
async function chesscomArchives(name: string, signal?: AbortSignal): Promise<string[]> {
  const data = await chesscomJson<{ archives?: string[] }>(`${CHESSCOM_API}/${encodeURIComponent(name.toLowerCase())}/games/archives`, name, signal)
  return [...(data.archives ?? [])].reverse()
}

async function chesscomMonth(url: string, name: string, signal?: AbortSignal): Promise<ChesscomGame[]> {
  return (await chesscomJson<{ games?: ChesscomGame[] }>(url, name, signal)).games ?? []
}

/** A Chess.com player's last games (standard chess only), newest first: this month's, and earlier months' until
 * there are `max` or three months have been read. */
export async function fetchChesscomRecent(name: string, max = 20, signal?: AbortSignal): Promise<RecentGames> {
  const archives = await chesscomArchives(name, signal)
  const games: ImportedGame[] = []
  let hidden = 0
  for (const month of archives.slice(0, 3)) {
    const all = (await chesscomMonth(month, name, signal)).filter(g => g.pgn)
    const standard = all.filter(g => (g.rules ?? 'chess') === 'chess')
    hidden += all.length - standard.length
    games.push(...standard.sort((a, b) => (b.end_time ?? 0) - (a.end_time ?? 0)).map(chesscomGame))
    if (games.length >= max) break
  }
  return { games: games.slice(0, max), hidden }
}

const gameIdOf = (url: string | undefined) => url?.replace(/[?#].*$/, '').split('/').pop()

/** The players and month of a Chess.com game from its unofficial per-game endpoint, or null when the browser
 * can't read it. Never throws for a site that refuses us. */
async function chesscomGameHint(id: string, type: 'live' | 'daily', signal?: AbortSignal): Promise<{ players: string[]; month: string } | null> {
  const timeout = AbortSignal.timeout(6000)
  try {
    const res = await fetch(`https://www.chess.com/callback/${type}/game/${id}`, {
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
      credentials: 'omit',
    })
    if (!res.ok) return null
    const data = (await res.json()) as { game?: { pgnHeaders?: Record<string, string> } }
    const h = data.game?.pgnHeaders
    const date = /^(\d{4})\.(\d{2})/.exec(h?.Date ?? '')
    const players = [h?.White, h?.Black].filter((p): p is string => !!p && USERNAME.test(p))
    return players.length && date ? { players, month: `${date[1]}/${date[2]}` } : null
  } catch (err) {
    if (signal?.aborted) throw err
    return null
  }
}

/** One Chess.com game by id. With `username`, search that player's months (newest first, up to two years);
 * without, try the unofficial endpoint and fail with `needsUsername` if the browser can't use it. */
export async function fetchChesscomGame(
  id: string,
  type: 'live' | 'daily' | null,
  username?: string,
  signal?: AbortSignal,
): Promise<ImportedGame> {
  const matches = (g: ChesscomGame) => gameIdOf(g.url) === id && (!type || g.url?.includes(`/${type}/`))
  const notFound = (who: string) =>
    new ImportError(`Couldn't find that game among ${who}’s Chess.com games. Check the username, or paste the PGN.`, true)

  if (!username) {
    const hint = await chesscomGameHint(id, type ?? 'live', signal)
    if (!hint) throw new ImportError('To open a Chess.com link, also enter the Chess.com username of one of its players.', true)
    for (const player of hint.players) {
      const [year, month] = hint.month.split('/').map(Number)
      // A game that started on the last evening of a month can end, and be filed, in the next one.
      const next = month === 12 ? `${year + 1}/01` : `${year}/${String(month + 1).padStart(2, '0')}`
      for (const m of [hint.month, next]) {
        try {
          const found = (await chesscomMonth(`${CHESSCOM_API}/${player.toLowerCase()}/games/${m}`, player, signal)).find(matches)
          if (found?.pgn) return chesscomGame(found)
        } catch (err) {
          if (!(err instanceof ImportError)) throw err
        }
      }
    }
    throw new ImportError('To open a Chess.com link, also enter the Chess.com username of one of its players.', true)
  }

  const archives = await chesscomArchives(username, signal)
  for (const month of archives.slice(0, 24)) {
    const found = (await chesscomMonth(month, username, signal)).find(matches)
    if (found?.pgn) {
      if ((found.rules ?? 'chess') !== 'chess') throw new ImportError(`That game is ${found.rules}. Chess Explainer reviews standard chess only.`)
      return chesscomGame(found)
    }
  }
  throw notFound(username)
}

/** Which side `name` played in a game, if either. */
export function sideOf(game: ImportedGame, name: string | undefined): 'white' | 'black' | null {
  const n = name?.trim().toLowerCase()
  if (!n) return null
  if (game.white.name.toLowerCase() === n) return 'white'
  if (game.black.name.toLowerCase() === n) return 'black'
  return null
}
