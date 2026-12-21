import { useId, useMemo, useRef, useState, type ChangeEvent, type FormEvent, type ReactNode } from 'react'

import type { AnalyseOptions } from '../../lib/api'
import { asReport } from '../../lib/game'
import { splitGames } from '../../lib/pgn'
import { MAX_RATING, MIN_RATING, POOLS, modelRating, ratingFromHeaders, type Pool } from '../../lib/ratings'
import { loadRating, saveRating } from '../../lib/storage'
import type { GameReport, Perspective, ServerStatus } from '../../types'
import { Icon } from '../Icon'
import { Segmented } from '../ui/Segmented'
import { GamePicker } from './GamePicker'
import { ImportGame } from './ImportGame'
import { ServerNotice } from './ServerNotice'

export interface StartCardProps {
  /** `'checking'` until the server has answered, `null` when there is none (static hosting). */
  status: ServerStatus | null | 'checking'
  /** The analysis request is on its way and the first event has not arrived. */
  connecting: boolean
  /** The server's message for a request it refused, shown verbatim; '' for none. */
  error: string
  onAnalyse: (request: AnalyseOptions) => void
  onCancel: () => void
  /** A .json file that is a Chess Explainer report; `report` is its parsed content. */
  onOpenFile: (file: File, report: GameReport) => void
  perspective: Perspective
  onPerspective: (perspective: Perspective) => void
}

type PovValue = 'white' | 'black' | 'neutral'

const POV_OPTIONS = [
  { value: 'white', label: 'I was White' },
  { value: 'black', label: 'I was Black' },
  { value: 'neutral', label: 'Neutral' },
] as const

const PLACEHOLDER = '[Event "Club night"]\n[White "You"] [Black "Opponent"]\n\n1. e4 d5 2. exd5 Qxd5 3. Nc3 Qe6+ 4. Be2 b6 …'

function ErrorLine({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <p id={id} role="alert" className="mt-2 border-l-2 border-coral pl-3 text-ui text-coral">
      {children}
    </p>
  )
}

/** "Review a game": paste or upload a PGN, pick a point of view and start the analysis; or, without an engine,
 * open a saved report (spec §7.21). */
export function StartCard({ status, connecting, error, onAnalyse, onCancel, onOpenFile, perspective, onPerspective }: StartCardProps) {
  const ids = { title: useId(), help: useId(), pgnError: useId(), pov: useId(), rating: useId(), pool: useId(), ratingHelp: useId() }
  const [pgn, setPgn] = useState('')
  const [gameIndex, setGameIndex] = useState(1)
  const [pgnError, setPgnError] = useState('') // our own: an empty paste
  const [fileError, setFileError] = useState('')
  const [dismissed, setDismissed] = useState('') // the server's message the reader has since edited away from
  const textarea = useRef<HTMLTextAreaElement>(null)
  const pgnFile = useRef<HTMLInputElement>(null)
  const jsonFile = useRef<HTMLInputElement>(null)

  const checking = status === 'checking'
  const live = checking || (status !== null && status.ok)
  const games = useMemo(() => splitGames(pgn), [pgn])
  const picked = Math.min(gameIndex, Math.max(games.length, 1))
  const shownError = pgnError || (!connecting && error && error !== dismissed ? error : '')

  // The reader's rating, when the server has a human model: the PGN's for their side, unless they edit it for
  // this game; otherwise what they typed last time.
  const askRating = status !== null && status !== 'checking' && !!status.human_levels?.length && perspective !== null
  const fromPgn = perspective && games.length ? ratingFromHeaders(games[picked - 1].headers, perspective) : null
  const ratingKey = `${perspective}:${picked}:${fromPgn?.rating}:${fromPgn?.pool}`
  const [ratingEdit, setRatingEdit] = useState<{ key: string; rating: string; pool: Pool } | null>(null)
  const [savedRating] = useState(loadRating)
  const shownRating =
    ratingEdit && ratingEdit.key === ratingKey
      ? ratingEdit
      : fromPgn
        ? { rating: String(fromPgn.rating), pool: fromPgn.pool }
        : { rating: savedRating ? String(savedRating.rating) : '', pool: savedRating?.pool ?? ('chesscom_rapid' as Pool) }
  const ratingValue = /^\d{3,4}$/.test(shownRating.rating.trim()) ? Number(shownRating.rating.trim()) : null
  const editRating = (rating: string, pool: Pool) => {
    setRatingEdit({ key: ratingKey, rating, pool })
    if (/^\d{3,4}$/.test(rating.trim())) saveRating(Number(rating.trim()), pool)
  }

  const edit = (text: string) => {
    setPgn(text)
    setGameIndex(1)
    setPgnError('')
    setDismissed(error)
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (connecting || checking) return
    const text = pgn.trim()
    if (!text) {
      setPgnError('Paste a game in PGN first.')
      textarea.current?.focus()
      return
    }
    setPgnError('')
    setDismissed('')
    const ratings =
      askRating && perspective && ratingValue !== null ? { [perspective]: { rating: ratingValue, pool: shownRating.pool } } : undefined
    onAnalyse({ pgn: text, game: games.length > 1 ? picked : 1, perspective, ...(ratings ? { ratings } : {}) })
  }

  const readPgn = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = '' // choosing the same file again must fire again
    if (!file) return
    try {
      edit(await file.text())
      setFileError('')
    } catch {
      setFileError("Couldn't read that file.")
    }
  }

  const readReport = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    let report: GameReport | null = null
    try {
      report = asReport(JSON.parse(await file.text()))
    } catch {
      // not JSON: handled as an invalid report below
    }
    if (!report) {
      setFileError("That file isn't a Chess Explainer report.")
      return
    }
    setFileError('')
    onOpenFile(file, report)
  }

  const inputs = (
    <>
      <input ref={pgnFile} type="file" accept=".pgn,.txt,text/plain" hidden tabIndex={-1} onChange={readPgn} />
      <input ref={jsonFile} type="file" accept=".json,application/json" hidden tabIndex={-1} onChange={readReport} />
    </>
  )
  const fileErrorLine = fileError && <ErrorLine>{fileError}</ErrorLine>

  if (!live) {
    return (
      <section aria-labelledby={ids.title} className="rounded-lg border border-hairline bg-canvas px-5 py-6 md:p-8">
        <h2 id={ids.title} className="text-title-lg text-ink">
          Open a report
        </h2>
        <p className="mt-1 text-ui text-muted">Open a .json report saved from Chess Explainer, or pick one of the classics below.</p>
        <div className="mt-6">
          <button type="button" className="btn btn-primary" onClick={() => jsonFile.current?.click()}>
            <Icon name="file" />
            Open a report (.json)
          </button>
          {fileErrorLine}
        </div>
        <ServerNotice status={status} className="mt-6" />
        {inputs}
      </section>
    )
  }

  return (
    <section aria-labelledby={ids.title} className="rounded-lg border border-hairline bg-canvas px-5 py-6 md:p-8">
      <h2 id={ids.title} className="text-title-lg text-ink">
        Review a game
      </h2>
      <p className="mt-1 text-ui text-muted">Import a game from Lichess or Chess.com, or paste a PGN from any database.</p>

      <ImportGame
        className="mt-5"
        disabled={connecting}
        onGame={(game, side) => {
          edit(game.pgn)
          if (side) onPerspective(side)
        }}
      />

      <form onSubmit={submit} noValidate className="mt-6 border-t border-hairline pt-6">
        <p id={ids.help} className="text-ui font-medium text-ink">
          PGN
        </p>

        <div className="mt-2">
          <textarea
            ref={textarea}
            value={pgn}
            onChange={e => edit(e.target.value)}
            readOnly={connecting}
            placeholder={PLACEHOLDER}
            aria-label="PGN"
            aria-describedby={[ids.help, shownError && ids.pgnError].filter(Boolean).join(' ')}
            aria-invalid={shownError ? true : undefined}
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
            className={[
              'block h-[188px] min-h-24 w-full resize-y rounded-sm border bg-canvas px-4 py-3 text-ui-relaxed text-ink tabular-nums',
              'placeholder:text-border-strong read-only:bg-surface-soft focus-visible:shadow-[0_0_0_1px_var(--color-focus)] focus-visible:outline-hidden',
              shownError ? 'border-coral' : 'border-hairline focus-visible:border-focus',
            ].join(' ')}
          />
          {shownError && <ErrorLine id={ids.pgnError}>{shownError}</ErrorLine>}
        </div>

        {games.length > 1 && <GamePicker games={games} value={picked} onChange={setGameIndex} className="mt-4" />}

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="mr-1 text-ui text-muted">or</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => pgnFile.current?.click()}>
            <Icon name="upload" />
            Upload .pgn
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => jsonFile.current?.click()}>
            <Icon name="file" />
            Open a report (.json)
          </button>
        </div>
        {fileErrorLine}

        <div className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-2">
          <span id={ids.pov} className="text-ui font-medium text-ink">
            Point of view
          </span>
          <Segmented<PovValue>
            labelledBy={ids.pov}
            value={perspective ?? 'neutral'}
            options={POV_OPTIONS}
            onChange={value => onPerspective(value === 'neutral' ? null : value)}
          />
        </div>
        <p className="mt-3 text-ui text-muted">
          Pick your side and the explanations talk to you: “after 19...Qxf6, you give up a knight for a pawn.”
        </p>

        {askRating && (
          <div className="mt-5">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
              <label htmlFor={ids.rating} className="text-ui font-medium text-ink">
                Your rating
              </label>
              <input
                id={ids.rating}
                inputMode="numeric"
                autoComplete="off"
                value={shownRating.rating}
                onChange={e => editRating(e.target.value, shownRating.pool)}
                placeholder="1500"
                aria-describedby={ids.ratingHelp}
                className="h-11 w-24 rounded-sm border border-hairline bg-canvas px-3 text-ui text-ink tabular-nums focus-visible:border-focus focus-visible:shadow-[0_0_0_1px_var(--color-focus)] focus-visible:outline-hidden"
              />
              <label htmlFor={ids.pool} className="sr-only">
                Rating pool
              </label>
              <select
                id={ids.pool}
                value={shownRating.pool}
                onChange={e => editRating(shownRating.rating, e.target.value as Pool)}
                className="h-11 rounded-sm border border-hairline bg-canvas px-3 text-ui text-ink focus-visible:border-focus focus-visible:shadow-[0_0_0_1px_var(--color-focus)] focus-visible:outline-hidden"
              >
                {POOLS.map(p => (
                  <option key={p.value} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
              {ratingValue !== null && (
                <span className="text-ui text-muted" aria-live="polite">
                  ≈ {modelRating(ratingValue, shownRating.pool)} on the human model’s scale
                </span>
              )}
            </div>
            <p id={ids.ratingHelp} className="mt-2 text-ui text-muted">
              {fromPgn && !(ratingEdit && ratingEdit.key === ratingKey) ? 'From the PGN. ' : ''}
              Explanations then say what players around your level would play. Other sites’ ratings are converted to
              Lichess blitz (give or take about 100 points), between {MIN_RATING} and {MAX_RATING}.
            </p>
          </div>
        )}

        <div className="mt-7 flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-hairline pt-6">
          <button type="submit" className="btn btn-primary" disabled={checking} aria-busy={connecting || undefined} aria-disabled={connecting || undefined}>
            {connecting ? (
              <>
                <Icon name="spinner" className="size-4" />
                Starting…
              </>
            ) : (
              'Analyse game'
            )}
          </button>
          {connecting && (
            <button type="button" className="btn btn-secondary" onClick={onCancel}>
              Cancel
            </button>
          )}
          <p className="min-w-48 flex-1 text-ui text-muted">
            {checking ? (
              'Checking for the engine…'
            ) : (
              <>
                About <b className="font-medium text-ink">30 s</b> for a 40-move game. You can start reading after the first move.
              </>
            )}
          </p>
        </div>
      </form>
      {inputs}
    </section>
  )
}
