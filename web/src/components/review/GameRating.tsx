import { useEffect, useId, useRef, useState } from 'react'

import { type GameRating as Estimate, ratingScales } from '../../lib/performance'
import { POOLS } from '../../lib/ratings'

export interface GameRatingProps {
  estimate: Estimate
  /** "White" or "Black", for the button's label. */
  who: string
}

/** One player's game rating: the number in the game's own pool. Hovering or focusing it shows the same number on the
 * other rating scales; a tap toggles it too, since touch screens have no hover. Escape or a tap elsewhere closes it. */
export function GameRating({ estimate, who }: GameRatingProps) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLSpanElement>(null)
  const pool = POOLS.find(p => p.value === estimate.pool)?.label ?? ''

  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const shown = open ? 'visible opacity-100' : 'invisible opacity-0'
  return (
    <span ref={ref} className="group relative inline-block">
      <button
        type="button"
        className="cursor-help font-medium text-ink tabular-nums underline decoration-muted decoration-dotted underline-offset-4"
        aria-label={`${who} game rating about ${estimate.display}, ${pool}. Show on other rating scales`}
        aria-describedby={id}
        aria-expanded={open}
        onClick={() => setOpen(o => !o)}
        onFocus={e => e.currentTarget.matches(':focus-visible') && setOpen(true)}
        onBlur={() => setOpen(false)}
      >
        {estimate.display}
      </button>
      <span
        id={id}
        role="tooltip"
        className={`${shown} absolute top-full right-0 z-20 mt-1 w-60 rounded-sm bg-ink px-3 py-2 text-left text-small font-normal text-white shadow-md transition-opacity group-hover:visible group-hover:opacity-100`}
      >
        <span className="block text-surface-strong">{`${who} played like a player rated about ${estimate.display} on ${pool}`}</span>
        <span className="mt-1.5 grid grid-cols-[minmax(0,1fr)_auto] gap-x-3">
          {ratingScales(estimate).map(row => (
            <span key={row.pool} className="contents">
              <span className={row.pool === estimate.pool ? 'font-medium' : ''}>{row.label}</span>
              <span className={`text-right tabular-nums ${row.pool === estimate.pool ? 'font-medium' : ''}`}>{row.display}</span>
            </span>
          ))}
        </span>
        <span className="mt-1.5 block text-surface-strong">An estimate from this game's average loss alone. One game says little: on rated Lichess games it was within 350 points of the real rating about half the time.</span>
      </span>
    </span>
  )
}
