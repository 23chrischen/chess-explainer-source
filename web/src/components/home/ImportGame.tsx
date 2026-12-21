import { useEffect, useId, useRef, useState, type FormEvent } from 'react'

import {
  ImportError,
  SITE_NAMES,
  fetchChesscomGame,
  fetchChesscomRecent,
  fetchLichessGame,
  fetchLichessRecent,
  parseImportInput,
  sideOf,
  type ImportedGame,
  type RecentGames,
  type Site,
} from '../../lib/importGames'
import { loadImportSite, loadImportUser, saveImportSite, saveImportUser } from '../../lib/storage'
import { Icon } from '../Icon'
import { Segmented } from '../ui/Segmented'

export interface ImportGameProps {
  /** A game was fetched. `side` is the one the reader played, when their username says so. */
  onGame: (game: ImportedGame, side: 'white' | 'black' | null) => void
  disabled?: boolean
  className?: string
}

const SITE_OPTIONS = [
  { value: 'lichess', label: 'Lichess' },
  { value: 'chesscom', label: 'Chess.com' },
] as const

const FIELD =
  'h-11 rounded-sm border border-hairline bg-canvas px-3 text-ui text-ink focus-visible:border-focus focus-visible:shadow-[0_0_0_1px_var(--color-focus)] focus-visible:outline-hidden'

function when(ms: number | null): string {
  if (!ms) return ''
  const date = new Date(ms)
  const sameYear = date.getFullYear() === new Date().getFullYear()
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', ...(sameYear ? {} : { year: 'numeric' }) })
}

function outcome(game: ImportedGame, side: 'white' | 'black' | null): string {
  if (game.result === '1/2-1/2') return 'Draw'
  const winner = game.result === '1-0' ? 'white' : game.result === '0-1' ? 'black' : null
  if (!winner) return ''
  if (side) return winner === side ? 'Won' : 'Lost'
  return winner === 'white' ? '1-0' : '0-1'
}

const player = (p: ImportedGame['white']) => (p.rating ? `${p.name} (${p.rating})` : p.name)

/** "Import from Lichess or Chess.com": a game link loads that game; a username lists the player's recent games
 * to pick from. The reader's browser fetches from the site directly; only the PGN reaches our server, when they
 * press Analyse. */
export function ImportGame({ onGame, disabled, className }: ImportGameProps) {
  const ids = { input: useId(), site: useId(), user: useId(), remember: useId(), note: useId(), status: useId() }
  const [site, setSite] = useState<Site>(loadImportSite)
  const [remembered] = useState(() => ({ lichess: loadImportUser('lichess'), chesscom: loadImportUser('chesscom') }))
  const [text, setText] = useState(() => remembered[site] || remembered.lichess || remembered.chesscom)
  const [linkUser, setLinkUser] = useState(remembered.chesscom)
  const [askUser, setAskUser] = useState(false)
  const [remember, setRemember] = useState(!!(remembered.lichess || remembered.chesscom))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [loaded, setLoaded] = useState('')
  const [picked, setPicked] = useState('')
  const [list, setList] = useState<(RecentGames & { site: Site; name: string }) | null>(null)
  const abort = useRef<AbortController | null>(null)

  useEffect(() => () => abort.current?.abort(), [])

  const target = parseImportInput(text)
  const isUser = target?.kind === 'user'
  const userSite: Site = target?.kind === 'user' && target.site ? target.site : site
  const isChesscomLink = target?.kind === 'game' && target.site === 'chesscom'

  const keep = (where: Site, name: string) => {
    if (remember) saveImportUser(where, name)
  }

  const toggleRemember = (on: boolean) => {
    setRemember(on)
    if (!on) {
      saveImportUser('lichess', '')
      saveImportUser('chesscom', '')
    }
  }

  const deliver = (game: ImportedGame, name: string | undefined) => {
    const side = sideOf(game, name)
    onGame(game, side)
    setPicked(game.url)
    setLoaded(`Loaded ${game.white.name} vs ${game.black.name}. Press Analyse game when you’re ready.`)
  }

  const find = async (e: FormEvent) => {
    e.preventDefault()
    if (busy || disabled) return
    setError('')
    setLoaded('')
    if (!target) {
      setError('Paste a Lichess or Chess.com game link, or type a username.')
      return
    }
    abort.current?.abort()
    const controller = new AbortController()
    abort.current = controller
    setBusy(true)
    try {
      if (target.kind === 'user') {
        const where = userSite
        const recent = where === 'lichess' ? await fetchLichessRecent(target.name, 20, controller.signal) : await fetchChesscomRecent(target.name, 20, controller.signal)
        setList({ ...recent, site: where, name: target.name })
        keep(where, target.name)
        if (!recent.games.length) setError(`No recent standard games for ${target.name} on ${SITE_NAMES[where]}.`)
      } else if (target.site === 'lichess') {
        setList(null)
        deliver(await fetchLichessGame(target.id, controller.signal), remembered.lichess || undefined)
      } else {
        setList(null)
        const name = linkUser.trim() || undefined
        const game = await fetchChesscomGame(target.id, target.type, name, controller.signal)
        if (name) keep('chesscom', name)
        setAskUser(false)
        deliver(game, name)
      }
    } catch (err) {
      if (controller.signal.aborted) return
      if (err instanceof ImportError) {
        setError(err.message)
        if (err.needsUsername) setAskUser(true)
      } else {
        setError('Something went wrong fetching that game. You can still paste the PGN.')
      }
    } finally {
      if (abort.current === controller) {
        abort.current = null
        setBusy(false)
      }
    }
  }

  return (
    <form onSubmit={find} noValidate className={className} aria-busy={busy || undefined}>
      <label htmlFor={ids.input} className="block text-ui font-medium text-ink">
        Import from Lichess or Chess.com
      </label>
      <div className="mt-2 flex flex-wrap gap-2">
        <input
          id={ids.input}
          value={text}
          onChange={e => {
            setText(e.target.value)
            setError('')
          }}
          placeholder="Game link or username"
          autoComplete="off"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          aria-describedby={[ids.note, error && ids.status].filter(Boolean).join(' ')}
          aria-invalid={error ? true : undefined}
          className={`${FIELD} min-w-0 flex-1 basis-56`}
        />
        <button type="submit" className="btn btn-secondary" disabled={disabled} aria-disabled={busy || undefined}>
          {busy ? <Icon name="spinner" className="size-4" /> : <Icon name="download" />}
          {isUser ? 'Find games' : 'Import'}
        </button>
      </div>

      {isUser && !(target.kind === 'user' && target.site) && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
          <span id={ids.site} className="text-ui text-muted">
            Look up on
          </span>
          <Segmented<Site>
            labelledBy={ids.site}
            value={site}
            options={SITE_OPTIONS}
            onChange={value => {
              setSite(value)
              saveImportSite(value)
              setError('')
            }}
          />
        </div>
      )}

      {isChesscomLink && askUser && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
          <label htmlFor={ids.user} className="text-ui text-muted">
            Chess.com username of either player
          </label>
          <input
            id={ids.user}
            value={linkUser}
            onChange={e => setLinkUser(e.target.value)}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            className={`${FIELD} w-48`}
          />
        </div>
      )}

      <div className="mt-3 flex items-center gap-2">
        <input id={ids.remember} type="checkbox" checked={remember} onChange={e => toggleRemember(e.target.checked)} className="size-4 accent-ink" />
        <label htmlFor={ids.remember} className="text-ui text-muted">
          Remember my username on this device
        </label>
      </div>
      <p id={ids.note} className="mt-2 text-ui text-muted">
        Your browser fetches the game from the site directly. Our server only receives the PGN.
      </p>

      <div id={ids.status} aria-live="polite">
        {error && (
          <p role="alert" className="mt-2 border-l-2 border-coral pl-3 text-ui text-coral">
            {error}
          </p>
        )}
        {loaded && <p className="mt-2 text-ui text-ink">{loaded}</p>}
      </div>

      {list && list.games.length > 0 && (
        <div className="mt-3">
          <p className="text-ui text-muted">
            Recent games of {list.name} on {SITE_NAMES[list.site]}
            {list.hidden > 0 && ` (${list.hidden} variant game${list.hidden === 1 ? '' : 's'} hidden)`}
          </p>
          <ul className="mt-2 max-h-72 divide-y divide-hairline overflow-y-auto rounded-sm border border-hairline">
            {list.games.map(game => {
              const side = sideOf(game, list.name)
              const opponent = side === 'white' ? game.black : side === 'black' ? game.white : null
              return (
                <li key={game.url || game.pgn.slice(0, 80)}>
                  <button
                    type="button"
                    disabled={disabled}
                    aria-current={picked === game.url || undefined}
                    onClick={() => deliver(game, list.name)}
                    className="flex w-full flex-wrap items-baseline gap-x-3 px-3 py-2 text-left text-ui hover:bg-surface-soft focus-visible:bg-surface-soft aria-[current]:bg-surface-soft aria-[current]:font-medium focus-visible:outline-hidden"
                  >
                    <span className="min-w-0 flex-1 truncate text-ink">
                      {opponent ? `${side === 'white' ? 'White' : 'Black'} vs ${player(opponent)}` : `${player(game.white)} vs ${player(game.black)}`}
                    </span>
                    <span className="text-muted tabular-nums">{[outcome(game, side), game.speed, when(game.endedAt)].filter(Boolean).join(' · ')}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </form>
  )
}
