import { useEffect, useRef } from 'react'

import { formatEta } from '../../lib/format'
import './AnalysingOverlay.css'

export interface AnalysingOverlayProps {
  status: 'connecting' | 'queued' | 'analysing'
  /** The move Stockfish is on (full-move number) and the game's length in full moves. */
  move: number
  totalMoves: number
  /** Share of plies analysed, 0 to 1. At 1 the report is being written. */
  fraction: number
  etaMs?: number
  onCancel: () => void
}

// The pawn from the board's own piece set (cburnett), so the spinner is a piece the reader already sees on the board.
const PAWN =
  'M22.5 9c-2.21 0-4 1.79-4 4 0 .89.29 1.71.78 2.38C17.33 16.5 16 18.59 16 21c0 2.03.94 3.84 2.41 5.03C15.41 27.09 11 31.58 11 39.5h23c0-7.92-4.41-12.41-7.41-13.47C28.06 24.84 29 23.03 29 21c0-2.41-1.33-4.5-3.28-5.62.49-.67.78-1.49.78-2.38 0-2.21-1.79-4-4-4z'

/** While a live analysis runs, the review sits dimmed under this card: a spinning pawn, where the engine is, and
 * Cancel. The review behind is inert until the analysis ends, and then opens on the overview. */
export function AnalysingOverlay({ status, move, totalMoves, fraction, etaMs, onCancel }: AnalysingOverlayProps) {
  const cancel = useRef<HTMLButtonElement>(null)
  useEffect(() => cancel.current?.focus({ preventScroll: true }), [])

  const finishing = status === 'analysing' && fraction >= 1
  const share = status === 'analysing' ? Math.max(0, Math.min(1, fraction)) : 0
  // The status line only changes between phases, so a screen reader hears each phase once, not every move.
  const phase =
    status === 'connecting'
      ? 'Starting the engine…'
      : status === 'queued'
        ? 'Waiting for another analysis to finish…'
        : finishing
          ? 'Writing the overview…'
          : 'Analysing your game…'
  const detail =
    status !== 'analysing' || finishing
      ? null
      : `Move ${move} of ${totalMoves}${etaMs !== undefined ? ` · about ${formatEta(etaMs)} left` : ''}`

  return (
    <div className="analysing-overlay fixed inset-0 z-40 flex items-center justify-center p-4" data-testid="analysing-overlay">
      <div className="w-full max-w-[360px] rounded-lg bg-canvas px-6 py-8 text-center shadow-popover">
        <div className="analysing-pawn mx-auto size-16" aria-hidden="true">
          <svg viewBox="0 0 45 45" className="size-full">
            <path d={PAWN} fill="var(--color-ink)" stroke="var(--color-ink)" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
        </div>
        <p role="status" aria-live="polite" className="mt-5 text-title-sm text-ink">
          {phase}
        </p>
        <p className="mt-1 min-h-5 text-ui text-muted" aria-hidden={detail ? undefined : true}>
          {detail}
        </p>
        <div
          className="mt-4 h-1 overflow-hidden rounded-full bg-surface-strong"
          role="progressbar"
          aria-label="Analysis progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(share * 100)}
          aria-valuetext={detail ?? phase}
        >
          <div className="h-full bg-ink transition-[width] duration-300" style={{ width: `${share * 100}%` }} />
        </div>
        <p className="mt-4 text-ui text-muted">Your review opens on the overview when it is ready.</p>
        <button ref={cancel} type="button" className="btn btn-secondary btn-sm mt-6" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  )
}
