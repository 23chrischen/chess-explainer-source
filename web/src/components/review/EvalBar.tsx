import type { CSSProperties } from 'react'

import type { EvalBarData } from '../../lib/format'
import type { Side } from '../../types'
import './EvalBar.css'

export interface EvalBarProps {
  /** White's share of the bar, 0-100; null draws the neutral (grey) bar. */
  whitePercent: number | null
  /** The short figure on the bar: "0.8", "4.8", "12", "#3". */
  label: string
  /** The side ahead: the figure sits at its end of the bar. */
  leader: Side
  /** The board is flipped (Black at the bottom): White's share grows from the top, or from the right. */
  flipped: boolean
  /** Vertical beside the board, or the 6px strip above it on mobile (no figure). */
  orientation: 'vertical' | 'horizontal'
  /** The exact evaluation for the accessible name ("+4.83", "#3"). The figure on the bar is rounded, so without
   * this the name is derived from `label`. */
  evalText?: string
  className?: string
}

/** What the bar is for a screen reader: "Evaluation +4.83, White is better." */
function describeEval(
  whitePercent: number | null,
  label: string,
  leader: Side,
  evalText?: string,
): string {
  if (whitePercent === null) return 'Evaluation not available for this position.'
  const side = leader === 'white' ? 'White' : 'Black'
  const text = evalText || label
  if (text.startsWith('#')) {
    const moves = text.slice(1).replace(/^[-−]/, '')
    return moves ? `Evaluation: mate in ${moves}, ${side} is winning.` : `Evaluation: checkmate, ${side} wins.`
  }
  if (/^[+−-]?0(\.0+)?$/.test(text)) return 'Evaluation 0.0, the position is equal.'
  const signed = /^[+−-]/.test(text) ? text : `${leader === 'white' ? '+' : '−'}${text}`
  return `Evaluation ${signed}, ${side} is better.`
}

/** The evaluation bar: Black's share is ink, White's is canvas, and the figure sits at the leader's end. Neutral
 * (surface-strong, no figure) when there is nothing to show: a move not analysed yet, or a preview step. */
export function EvalBar({ whitePercent, label, leader, flipped, orientation, evalText, className }: EvalBarProps) {
  const neutral = whitePercent === null
  const horizontal = orientation === 'horizontal'
  const percent = neutral ? 0 : Math.max(0, Math.min(100, whitePercent))
  // White's end is the bottom (the left on the mobile strip); flipping the board swaps the ends.
  const whiteEnd = flipped ? 'top' : 'bottom'
  const blackEnd = flipped ? 'bottom' : 'top'

  return (
    <div
      className={['evalbar', horizontal && 'evalbar-h', className].filter(Boolean).join(' ')}
      role="img"
      aria-label={describeEval(whitePercent, label, leader, evalText)}
      data-neutral={neutral ? '' : undefined}
      data-flip={flipped ? '' : undefined}
      data-orientation={orientation}
    >
      <div className="evalbar-white" style={{ '--w': `${percent}%` } as CSSProperties} />
      {!neutral && !horizontal && label && (
        <span className="evalbar-label" data-on={leader} data-end={leader === 'white' ? whiteEnd : blackEnd} aria-hidden="true">
          {label}
        </span>
      )}
    </div>
  )
}

/** The `eval` prop of `Stage`: the bar's data plus the exact evaluation for its accessible name. */
export type StageEval = EvalBarData & { evalText?: string }
