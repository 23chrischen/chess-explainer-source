import { useEffect } from 'react'

import { classStyle } from '../../lib/classification'
import { centerInScroller } from '../../lib/useScrollEdges'
import type { Classification } from '../../types'
import { Badge } from '../Badge'
import { Icon } from '../Icon'
import { useScrollBox } from './moveNav'

export interface KeyMomentRailItem {
  ply: number
  /** "19.Nxf6+" */
  ref: string
  cls: Classification
}

export interface KeyMomentRailProps {
  items: KeyMomentRailItem[]
  /** The game ply shown. */
  currentPly: number
  /** The game move a line preview was started from: its chip is outlined instead of filled. */
  anchorPly: number | null
  /** "Mistakes so far" while the analysis is live (no report, so no key moments yet). */
  title: 'Key moments' | 'Mistakes so far'
  /** The move Stockfish is on, shown last as a disabled chip with a spinner (live only). */
  pending?: { ref: string }
  onSelect: (ply: number) => void
  /** Chips wrap onto further rows instead of scrolling sideways (the touch layouts). */
  wrap?: boolean
  className?: string
}

/** A row of one chip per key moment (spec §7.17), each with its class badge and move. Hidden by the caller at ply 0
 * and while the overview is open; on the desktop workspace it also hides itself when the panel is narrower than
 * 520px (`@container panel`). A finished game with no key moments renders nothing. */
export function KeyMomentRail({ items, currentPly, anchorPly, title, pending, onSelect, wrap, className }: KeyMomentRailProps) {
  const [box, boxRef] = useScrollBox('x')
  const live = title === 'Mistakes so far'

  useEffect(() => {
    const row = box.current
    const chip = row?.querySelector<HTMLElement>('[aria-current="true"]')
    if (row && chip && !wrap) centerInScroller(row, chip, 'x', true)
  }, [box, currentPly, wrap])

  if (!items.length && !live) return null

  const chips = (
    <>
      {items.map(item => {
        const anchor = anchorPly === item.ply
        const current = !anchor && currentPly === item.ply
        return (
          <button
            key={item.ply}
            type="button"
            className="chip"
            aria-current={current ? 'true' : undefined}
            data-anchor={anchor ? '' : undefined}
            aria-label={`${item.ref}, ${classStyle(item.cls).label}`}
            onClick={() => onSelect(item.ply)}
          >
            <Badge cls={item.cls} />
            {item.ref}
          </button>
        )
      })}
      {pending && (
        <button type="button" className="chip" disabled aria-label={`${pending.ref}, analysing now`}>
          <span className="grid size-[18px] place-items-center" aria-hidden="true">
            <Icon name="spinner" size={16} />
          </span>
          {pending.ref}
        </button>
      )}
      {!items.length && !pending && <span className="text-ui text-muted">None so far.</span>}
    </>
  )

  return (
    <nav aria-label={title} className={['@container flex min-h-8 items-center gap-3 @max-rail/panel:hidden', className].filter(Boolean).join(' ')}>
      <span className="sr-only flex-none text-micro text-muted uppercase @rail:not-sr-only @rail:whitespace-nowrap">{title}</span>
      {wrap ? (
        <div className="flex min-w-0 flex-1 flex-wrap gap-2">{chips}</div>
      ) : (
        <div ref={boxRef} className="scroll-x -mx-1 -my-1 flex min-w-0 flex-1 items-center gap-2 px-1 py-1">
          {chips}
        </div>
      )}
    </nav>
  )
}
