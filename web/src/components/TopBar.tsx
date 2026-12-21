import type { ReactNode } from 'react'

import type { LayoutMode } from '../lib/useLayout'
import type { ServerStatus } from '../types'
import { Icon } from './Icon'
import { OverflowMenu, type OverflowItem } from './review/OverflowMenu'
import { ProgressHeader, ProgressLine, type ProgressHeaderProps } from './review/ProgressHeader'

/** The mark: an ink square with three cream and coral cells, the board in miniature. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg className={['size-6 flex-none', className].filter(Boolean).join(' ')} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <rect width="24" height="24" rx="6" fill="#181d26" />
      <rect x="5" y="5" width="7" height="7" fill="#f5e9d4" />
      <rect x="12" y="12" width="7" height="7" fill="#f5e9d4" />
      <rect x="12" y="5" width="7" height="7" fill="#aa2d00" />
    </svg>
  )
}

const WORDMARK = 'Chess Explainer'

/** The engine's state at the right of the Home top bar (spec §7.2): a dot, then the engine in ink and the rest muted.
 * On a phone only the first part shows. */
export function EngineStatus({ status }: { status: ServerStatus | null | 'checking' }) {
  let dot = 'bg-border-strong'
  let strong: ReactNode
  let rest = ''
  if (status === 'checking') {
    strong = 'Checking for the engine…'
  } else if (status === null) {
    strong = 'No engine'
    rest = ' · reports and classics only'
  } else if (!status.ok) {
    dot = 'bg-coral'
    strong = "Stockfish isn't available"
  } else {
    dot = 'bg-success-border'
    strong = status.engine || 'Stockfish'
    const workers = status.workers ? `${status.workers} ${status.workers === 1 ? 'worker' : 'workers'}` : ''
    rest = ` ready${[status.settings, workers].filter(Boolean).map(part => ` · ${part}`).join('')}`
  }
  return (
    <p className="flex min-w-0 items-center gap-2 text-ui whitespace-nowrap text-muted" role="status">
      <span className={`size-2 flex-none rounded-full ${dot}`} aria-hidden="true" />
      <span className="min-w-0 truncate">
        <b className="font-medium text-ink">{strong}</b>
        <span className="max-md:hidden">{rest}</span>
      </span>
    </p>
  )
}

const NAV = [
  { id: 'classics', label: 'Classics' },
  { id: 'recent', label: 'Recent games' },
  { id: 'how-it-reads', label: 'How it reads' },
] as const

function scrollToSection(id: string) {
  const reduced = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  document.getElementById(id)?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
}

export interface HomeTopBarProps {
  variant: 'home'
  status: ServerStatus | null | 'checking'
}

export interface ReviewTopBarProps {
  variant: 'review'
  mode: LayoutMode
  /** "{White} vs {Black}" and "{Result} · {Opening} ({ECO}) · {Event} · {Date}" (`gameIdentity`). */
  identity: { players: string; meta: string }
  overview: { pressed: boolean; disabled: boolean; onToggle: () => void }
  exportState: { disabled: boolean; onExport: () => void }
  /** Copy a link that carries the game, open at the move shown. `copied`: it just was. */
  share: { disabled: boolean; copied: boolean; onCopy: () => void }
  /** The analysis, while there is one to show (running, queued, cancelled or failed). It takes the place of the
   * Overview button, and of Export below 1200px. */
  live?: ProgressHeaderProps | null
  /** Touch layouts have no controls row, so flipping and the arrows live up here. */
  board: { arrowsOn: boolean; onToggleArrows: () => void; plansOn: boolean; onTogglePlans: () => void; onFlip: () => void }
  onShortcuts: () => void
  onNewGame: () => void
  onHome: () => void
  /** The keyboard button and the menu's shortcuts item are for pointers that have a keyboard. */
  showShortcuts: boolean
}

export type TopBarProps = HomeTopBarProps | ReviewTopBarProps

const ROW = 'flex min-w-0 items-center'

/** The top bar (spec §7.2). Home: the brand, links to the page's sections and the engine's state. Review: the brand,
 * the game's identity and its actions, with the analysis progress in the cluster (desktop) or in a row of its own
 * under the bar (touch). It is the positioned parent of the 2px progress line on its bottom edge. */
export function TopBar(props: TopBarProps) {
  return props.variant === 'home' ? <HomeBar status={props.status} /> : <ReviewBar {...props} />
}

function HomeBar({ status }: { status: ServerStatus | null | 'checking' }) {
  return (
    <header className="relative">
      <div className="mx-auto flex h-14 w-full max-w-[1376px] items-center gap-8 px-4 md:h-16 md:px-8 lg:px-12">
        <p className="flex items-center gap-2.5 text-label whitespace-nowrap text-ink">
          <BrandMark />
          {WORDMARK}
        </p>
        <nav aria-label="Sections" className="flex items-center gap-6 text-ui max-md:hidden">
          {NAV.map(link => (
            <button key={link.id} type="button" className="text-body active:text-ink" onClick={() => scrollToSection(link.id)}>
              {link.label}
            </button>
          ))}
        </nav>
        <div className="ml-auto flex min-w-0 items-center">
          <EngineStatus status={status} />
        </div>
      </div>
    </header>
  )
}

function ReviewBar({ mode, identity, overview, exportState, share, live, board, onShortcuts, onNewGame, onHome, showShortcuts }: ReviewTopBarProps) {
  const touch = mode === 'tablet' || mode === 'mobile'
  const mobile = mode === 'mobile'
  const items: OverflowItem[] = [
    ...(mobile
      ? [
          { id: 'overview', label: 'Overview', state: overview.pressed ? 'On' : undefined, disabled: overview.disabled, onSelect: overview.onToggle },
          { id: 'flip', label: 'Flip board', onSelect: board.onFlip },
          { id: 'arrows', label: 'Engine arrows', state: board.arrowsOn ? 'On' : 'Off', checked: board.arrowsOn, onSelect: board.onToggleArrows },
          { id: 'plans', label: 'Plan marks', state: board.plansOn ? 'On' : 'Off', checked: board.plansOn, onSelect: board.onTogglePlans },
        ]
      : []),
    { id: 'share', label: share.copied ? 'Link copied' : 'Copy link', disabled: share.disabled, onSelect: share.onCopy },
    { id: 'export', label: 'Export JSON', disabled: exportState.disabled, onSelect: exportState.onExport },
    ...(showShortcuts ? [{ id: 'shortcuts', label: 'Keyboard shortcuts', onSelect: onShortcuts }] : []),
    { id: 'new', label: 'New game', onSelect: onNewGame },
  ]

  const brand = (
    <button type="button" className="flex flex-none items-center gap-2.5 rounded-sm text-label whitespace-nowrap text-ink" aria-label={`${WORDMARK}, back to home`} onClick={onHome}>
      <BrandMark />
      {!mobile && WORDMARK}
    </button>
  )

  const identityBlock = mobile ? (
    <div className="min-w-0 flex-1">
      <h1 className="truncate text-ui font-medium text-ink">{identity.players}</h1>
      {identity.meta && <p className="truncate text-small text-muted">{identity.meta}</p>}
    </div>
  ) : (
    <div className={`${ROW} flex-1 items-baseline gap-3`}>
      <h1 className="max-w-full flex-none truncate text-label text-ink">{identity.players}</h1>
      {/* The names keep their room: the opening and event give way first. */}
      {identity.meta && <p className={`min-w-0 truncate text-ui text-muted ${live ? 'max-xl:hidden' : ''}`}>{identity.meta}</p>}
    </div>
  )

  return (
    <header className={`relative ${touch ? 'shadow-[inset_0_-1px_0_var(--color-hairline)]' : ''}`}>
      <div className={`${ROW} relative h-14 gap-4 px-[var(--page-x)] md:h-16 lg:gap-8`}>
        {brand}
        {identityBlock}
        <div className="ml-auto flex flex-none items-center gap-2">
          {mobile ? (
            <OverflowMenu items={items} />
          ) : touch ? (
            <>
              <button type="button" className="btn btn-secondary btn-sm" aria-pressed={overview.pressed} disabled={overview.disabled} onClick={overview.onToggle}>
                Overview
              </button>
              <button type="button" className="icon-btn" aria-label="Flip board" onClick={board.onFlip}>
                <Icon name="flip" />
              </button>
              <button type="button" className="icon-btn" aria-label="Engine arrows" aria-pressed={board.arrowsOn} onClick={board.onToggleArrows}>
                <Icon name="arrows" />
              </button>
              <button type="button" className="icon-btn" aria-label="Plan marks" aria-pressed={board.plansOn} onClick={board.onTogglePlans}>
                <Icon name="plans" />
              </button>
              <OverflowMenu items={items} />
            </>
          ) : (
            <>
              {live ? (
                <ProgressHeader {...live} line={false} className="mr-4" />
              ) : (
                <button type="button" className="btn btn-secondary btn-sm" aria-pressed={overview.pressed} disabled={overview.disabled} onClick={overview.onToggle}>
                  Overview
                </button>
              )}
              <button
                type="button"
                className={`btn btn-secondary btn-sm ${live ? 'max-xl:hidden' : ''}`}
                disabled={share.disabled}
                onClick={share.onCopy}
              >
                <Icon name={share.copied ? 'check' : 'copy'} />
                {share.copied ? 'Link copied' : 'Copy link'}
              </button>
              <button
                type="button"
                className={`btn btn-secondary btn-sm ${live ? 'max-xl:hidden' : ''}`}
                disabled={exportState.disabled}
                onClick={exportState.onExport}
              >
                <Icon name="download" />
                Export JSON
              </button>
              <button type="button" className="icon-btn" aria-label="Keyboard shortcuts" onClick={onShortcuts}>
                <Icon name="keyboard" />
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onNewGame}>
                New game
              </button>
            </>
          )}
        </div>
        {live && <ProgressLine status={live.status} fraction={live.fraction} frontierRef={live.frontierMove.ref} />}
      </div>
      {live && touch && (
        <div className="flex h-10 items-center px-[var(--page-x)]">
          <ProgressHeader {...live} line={false} className="w-full" />
        </div>
      )}
    </header>
  )
}
