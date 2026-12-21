import { useEffect, useId, useRef } from 'react'

import { formatAccuracy, formatPgnDate, gameIdentity, mistakeTallies, relativeDay, resultLabel, tallyText } from '../../lib/format'
import type { RecentGame } from '../../lib/storage'
import { Badge } from '../Badge'
import { Icon } from '../Icon'
import './RecentGames.css'

export interface RecentGamesProps {
  games: RecentGame[]
  onOpen: (id: string) => void
  onRemove: (id: string) => void
  onClear: () => void
  /** The browser refuses site storage, so nothing can be kept. */
  storageBlocked?: boolean
  /** The analysis server is run for other people: analysing a game sends it there. */
  hosted?: boolean
}

/** "Recent games": what this browser remembers, newest first (spec §7.21). */
export function RecentGames({ games, onOpen, onRemove, onClear, storageBlocked, hosted }: RecentGamesProps) {
  const heading = useId()
  const section = useRef<HTMLElement>(null)
  const refocus = useRef<string | null>(null)

  // After a row is removed, focus moves to the row that took its place (or the section when the list is empty).
  useEffect(() => {
    const id = refocus.current
    if (id === null) return
    refocus.current = null
    const target = (id && section.current?.querySelector<HTMLElement>(`[data-open="${CSS.escape(id)}"]`)) || section.current
    target?.focus()
  }, [games])

  const remove = (id: string, index: number) => {
    refocus.current = (games[index + 1] ?? games[index - 1])?.id ?? ''
    onRemove(id)
  }

  return (
    <section
      id="recent"
      ref={section}
      tabIndex={-1}
      aria-labelledby={heading}
      className="home-section grid gap-6 pt-16 outline-none focus-visible:outline-none lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)] lg:gap-16 lg:pt-24"
    >
      <div>
        <h2 id={heading} className="text-display-md text-ink">
          Recent games
        </h2>
        <p className="mt-3 text-[16px] leading-6 text-muted">{hosted ? 'Kept in this browser only.' : 'Kept in this browser only. Nothing is uploaded.'}</p>
        {games.length > 0 && (
          <button type="button" className="btn btn-secondary btn-sm mt-6" onClick={onClear}>
            Clear list
          </button>
        )}
      </div>

      <div className="recent-list min-w-0">
        {games.length === 0 ? (
          <p className="border-t border-ink py-4 text-[16px] leading-6 text-muted">
            {storageBlocked
              ? "This browser is blocking site storage, so recent games can't be kept here."
              : 'Games you open appear here. They stay in this browser only.'}
          </p>
        ) : (
          <ul role="list" className="recent-rows">
            {games.map((game, i) => (
              <RecentRow key={game.id} game={game} onOpen={onOpen} onRemove={() => remove(game.id, i)} />
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

function RecentRow({ game, onOpen, onRemove }: { game: RecentGame; onOpen: (id: string) => void; onRemove: () => void }) {
  const { report } = game
  const { players } = gameIdentity(report.headers)
  const meta = [resultLabel(report.headers.Result), report.opening, formatPgnDate(report.headers.Date)].filter(Boolean).join(' · ')
  const tallies = mistakeTallies(report)
  const white = formatAccuracy(report.white.accuracy)
  const black = formatAccuracy(report.black.accuracy)

  return (
    <li className="recent-row">
      <div className="recent-main">
        <p className="text-label text-ink">{players}</p>
        <p className="truncate text-ui text-muted">{meta}</p>
      </div>
      <div className="recent-stats">
        <p className="text-ui whitespace-nowrap text-muted tabular-nums">
          Accuracy <b className="font-medium text-ink">{white}</b> · <b className="font-medium text-ink">{black}</b>
        </p>
        <ul role="list" className="recent-tallies flex flex-wrap items-center gap-x-3 gap-y-1">
          {tallies.length === 0 ? (
            <li className="text-ui font-medium whitespace-nowrap text-success">No mistakes</li>
          ) : (
            tallies.map(({ cls, count }) => (
              <li key={cls} className="flex items-center gap-1.5 text-ui font-medium text-ink tabular-nums">
                <Badge cls={cls} />
                <span aria-hidden="true">{count}</span>
                <span className="sr-only">{tallyText(cls, count)}</span>
              </li>
            ))
          )}
        </ul>
        <p className="recent-when text-ui whitespace-nowrap text-muted">{relativeDay(game.savedAt)}</p>
      </div>
      <div className="recent-actions">
        <button type="button" className="btn btn-secondary btn-sm" data-open={game.id} aria-label={`Open ${players}`} onClick={() => onOpen(game.id)}>
          Open
        </button>
        <button type="button" className="icon-btn size-9" aria-label={`Remove ${players} from recent games`} onClick={onRemove}>
          <Icon name="close" size={16} />
        </button>
      </div>
    </li>
  )
}
