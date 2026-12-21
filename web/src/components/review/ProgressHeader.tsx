import type { ReactNode } from 'react'

import { formatEta } from '../../lib/format'

export interface ProgressHeaderProps {
  status: 'connecting' | 'queued' | 'analysing' | 'cancelled' | 'error'
  /** The move Stockfish is on: its full-move number and its ref ("12...O-O"). */
  frontierMove: { number: number; ref: string }
  /** Full moves in the game. */
  totalMoves: number
  /** Share of plies analysed, 0 to 1. At 1 the report is being written ("Finishing the summary…"). */
  fraction: number
  /** Time left; only passed once enough moves are analysed to tell. Shown from 1200px up. */
  etaMs?: number
  following: boolean
  onFollow: (on: boolean) => void
  onCancel: () => void
  onAgain: () => void
  /** For the row on a phone: `w-full` makes the buttons sit at the right edge. */
  className?: string
  /** Render the 2px progress line (default). It is absolutely positioned on the bottom edge of the nearest
   * positioned ancestor, which should be the top bar; pass false to place `ProgressLine` yourself. */
  line?: boolean
}

const DOT = 'size-2 flex-none rounded-full'

function Dot({ status, working }: { status: ProgressHeaderProps['status']; working: boolean }) {
  if (status === 'analysing' && working) return <span className={`${DOT} animate-live bg-success-border`} aria-hidden="true" />
  if (status === 'analysing') return <span className={`${DOT} bg-success-border`} aria-hidden="true" />
  if (status === 'error') return <span className={`${DOT} bg-coral`} aria-hidden="true" />
  if (status === 'cancelled') return <span className={`${DOT} shadow-[inset_0_0_0_1.5px_var(--color-border-strong)]`} aria-hidden="true" />
  return <span className={`${DOT} bg-border-strong`} aria-hidden="true" />
}

/** The live analysis in the top bar (spec §7.19): a pulsing dot, "Analysing move 12 of 27", the time left from
 * 1200px up, Follow live and Cancel; queued, cancelled and stopped analyses get their own wording and actions.
 * On a phone it is a row of its own under the top bar and the label shortens to "Move 12 of 27". */
export function ProgressHeader({
  status,
  frontierMove,
  totalMoves,
  fraction,
  etaMs,
  following,
  onFollow,
  onCancel,
  onAgain,
  className,
  line = true,
}: ProgressHeaderProps) {
  const at = `move ${frontierMove.number} of ${totalMoves}`
  const finishing = status === 'analysing' && fraction >= 1

  let label: ReactNode
  if (status === 'connecting') label = 'Starting the engine…'
  else if (status === 'queued') label = 'Waiting for another analysis to finish…'
  else if (status === 'cancelled') label = `Cancelled at ${at}`
  else if (status === 'error') label = `Analysis stopped at ${at}`
  else if (finishing) label = 'Finishing the summary…'
  else
    label = (
      <>
        <span className="md:hidden">Move</span>
        <span className="max-md:hidden">Analysing move</span>
        {` ${frontierMove.number} of ${totalMoves}`}
      </>
    )

  return (
    <div className={['flex min-w-0 items-center gap-3', className].filter(Boolean).join(' ')}>
      <Dot status={status} working={!finishing} />
      <p className="min-w-0 truncate text-ui whitespace-nowrap">
        <span className="font-medium text-ink">{label}</span>
        {status === 'analysing' && !finishing && etaMs !== undefined && (
          <span className="hidden text-muted xl:inline">{` · about ${formatEta(etaMs)} left`}</span>
        )}
      </p>
      <div className="ml-auto flex flex-none items-center gap-3">
        {status === 'analysing' && (
          <>
            <button type="button" className="btn btn-secondary btn-sm" aria-pressed={following} onClick={() => onFollow(!following)}>
              Follow live
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={onCancel}>
              Cancel
            </button>
          </>
        )}
        {(status === 'queued' || status === 'connecting') && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={onCancel}>
            Cancel
          </button>
        )}
        {(status === 'cancelled' || status === 'error') && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={onAgain}>
            Analyse again
          </button>
        )}
      </div>
      {line && <ProgressLine status={status} fraction={fraction} frontierRef={frontierMove.ref} />}
    </div>
  )
}

export interface ProgressLineProps {
  status: ProgressHeaderProps['status']
  fraction: number
  /** Names the move in the progress bar's value text. */
  frontierRef?: string
  className?: string
}

/** The 2px progress line on the top bar's bottom edge: ink on a surface-strong track. It is a progress bar while
 * the analysis runs; after it stopped it keeps showing where (in grey) and is no longer announced. */
export function ProgressLine({ status, fraction, frontierRef, className }: ProgressLineProps) {
  const live = status === 'analysing'
  const share = status === 'queued' || status === 'connecting' ? 0 : Math.max(0, Math.min(1, fraction))
  const a11y = live
    ? ({
        role: 'progressbar',
        'aria-label': 'Analysis progress',
        'aria-valuemin': 0,
        'aria-valuemax': 100,
        'aria-valuenow': Math.round(share * 100),
        'aria-valuetext': frontierRef ? `${Math.round(share * 100)}%, analysing ${frontierRef}` : undefined,
      } as const)
    : ({ 'aria-hidden': true } as const)

  return (
    <div className={['pointer-events-none absolute inset-x-0 bottom-0 h-0.5 bg-surface-strong', className].filter(Boolean).join(' ')} {...a11y}>
      <div className={`h-full ${live ? 'bg-ink' : 'bg-border-strong'}`} style={{ width: `${share * 100}%` }} />
    </div>
  )
}
