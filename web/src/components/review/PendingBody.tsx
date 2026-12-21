import type { MoveSkeleton } from '../../types'
import { formatEta } from '../../lib/format'

/** Why a move has no explanation yet. `analysing`: Stockfish is on this very move. `waiting`: it is on an earlier
 * one. `queued`: the analysis has not started. `stopped`: it was cancelled or failed before reaching it. */
export type PendingState = 'analysing' | 'queued' | 'waiting' | 'stopped'

export interface PendingInfo {
  state: PendingState
  /** Time until Stockfish reaches this move. */
  etaMs?: number
  /** The move Stockfish is on, "12...O-O". */
  frontierRef?: string
  /** Where a stopped analysis got to, in full moves: "cancelled at move 12 of 27". */
  stoppedAt?: { n: number; N: number }
  /** Why a stopped analysis stopped (default `cancelled`). */
  cause?: 'cancelled' | 'error'
}

export interface PendingBodyProps extends PendingInfo {
  skeletonMove: MoveSkeleton
  /** Jumps to the latest analysed move. The button is hidden without it (nothing is analysed yet). */
  onLatest?: () => void
}

const BARS = ['100%', '92%', '64%']

function readingText({ state, etaMs, stoppedAt, cause }: PendingInfo): string {
  if (state === 'stopped') {
    const where = stoppedAt ? ` at move ${stoppedAt.n} of ${stoppedAt.N}` : ''
    return `This move wasn't analysed: the analysis ${cause === 'error' ? 'stopped' : 'was cancelled'}${where}.`
  }
  const away = etaMs !== undefined && state !== 'queued' ? ` — about ${formatEta(etaMs)} away` : ''
  return `The explanation appears here as soon as Stockfish reaches this move${away}. You can keep reading the moves already analysed.`
}

/** The card body of a move Stockfish has not reached: what was played, when to expect more, and a skeleton (no
 * shimmer) where the text will go. */
export function PendingBody({ skeletonMove, onLatest, ...info }: PendingBodyProps) {
  const side = skeletonMove.color === 'white' ? 'White' : 'Black'
  return (
    <div>
      <h2 className="text-title-lg text-ink text-pretty">
        {side} played <span className="mv-self">{skeletonMove.ref}</span>.
      </h2>
      <p className="mt-4 max-w-reading text-reading text-body text-pretty">{readingText(info)}</p>
      <div className="mt-4 flex flex-col gap-3" aria-hidden="true">
        {BARS.map(width => (
          <div key={width} className="h-3 rounded-sm bg-surface-strong" style={{ width }} />
        ))}
      </div>
      {onLatest && (
        <button type="button" className="btn btn-secondary btn-sm mt-5" onClick={onLatest}>
          Go to the latest analysed move
        </button>
      )}
    </div>
  )
}
