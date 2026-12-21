import { useMemo } from 'react'

import { MoveCell } from './MoveList'
import { cellState, followInStrip, moveRows, useFollow, useScrollBox, type MoveNavProps } from './moveNav'

export type MoveStripProps = MoveNavProps

/** The moves as one horizontal row (spec §7.16): 40 high on the desktop workspace, 48 on a phone, with the move
 * number before each pair and the current move centred by scrollLeft. The 4px of padding keeps the cells' focus
 * rings inside the scroll area. */
export function MoveStrip(props: MoveStripProps) {
  const { skeleton, ply, keyPlies, className } = props
  const [box, boxRef] = useScrollBox('x')
  const rows = useMemo(() => moveRows(skeleton), [skeleton])

  useFollow(box, ply, followInStrip)

  return (
    <div
      ref={boxRef}
      role="group"
      aria-label="Moves"
      className={[
        'move-strip scroll-x h-12 items-center md:h-10',
        'max-md:[&_.mcell]:h-9',
        className,
      ].filter(Boolean).join(' ')}
    >
      <ol className="flex h-full list-none items-center gap-0.5 px-1">
        {rows.map(row => {
          const key = [row.white, row.black].some(m => m && keyPlies.has(m.ply))
          return (
            <li key={row.number} className="flex flex-none items-center">
              <span className={`pr-0.5 pl-2 text-ui tabular-nums ${key ? 'font-medium text-ink' : 'text-muted'}`}>{`${row.number}.`}</span>
              {row.white && <MoveCell {...cellState(props, row.white)} />}
              {row.black && <MoveCell {...cellState(props, row.black)} />}
            </li>
          )
        })}
      </ol>
    </div>
  )
}
