import { useMemo, type KeyboardEvent } from 'react'

import { isNotable } from '../../lib/classification'
import { moveAccessibleName } from '../../lib/format'
import type { MoveReport, MoveSkeleton } from '../../types'
import { Badge } from '../Badge'
import './MoveList.css'
import { cellAt, cellState, followInList, keepInView, moveRows, useFollow, useScrollBox, type MoveNavProps } from './moveNav'

export interface MoveListProps extends MoveNavProps {
  /** The game's ending sentence, shown after the last row. Leave it out while the analysis is live. */
  ending?: string
}

export interface MoveCellProps {
  move: MoveSkeleton
  report: MoveReport | undefined
  current: boolean
  anchor: boolean
  analysing: boolean
  tabbable: boolean
  onSelect: (ply: number) => void
}

/** One move: its SAN and, for a notable move, its class badge. The name a screen reader gets is "19.Nxf6+, Blunder". */
export function MoveCell({ move, report, current, anchor, analysing, tabbable, onSelect }: MoveCellProps) {
  const spinner = !report && analysing
  return (
    <button
      type="button"
      className="mcell"
      data-ply={move.ply}
      tabIndex={tabbable ? 0 : -1}
      aria-current={current ? 'true' : undefined}
      aria-label={moveAccessibleName(move, report, analysing)}
      data-anchor={anchor ? '' : undefined}
      data-pending={!report && !spinner ? '' : undefined}
      data-analysing={spinner ? '' : undefined}
      onClick={() => onSelect(move.ply)}
    >
      {move.san}
      {report && isNotable(report.classification) && <Badge cls={report.classification} />}
    </button>
  )
}

/** The moves of the game as a list of numbered rows in a card (spec §7.16): "Moves · 27 moves" header, a scrolling
 * `<ol>` with one row per move number, and the ending after the last row. Only the current move is a Tab stop;
 * ↑ and ↓ move between rows. The current row is scrolled into the middle when it leaves the visible band. */
export function MoveList(props: MoveListProps) {
  const { skeleton, ply, keyPlies, ending, className } = props
  const [box, boxRef] = useScrollBox('y')
  const rows = useMemo(() => moveRows(skeleton), [skeleton])
  const fullMoves = skeleton[skeleton.length - 1]?.move_number ?? 0

  useFollow(box, ply, followInList)

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if ((e.key !== 'ArrowUp' && e.key !== 'ArrowDown') || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return
    const from = (e.target as HTMLElement).closest<HTMLElement>('[data-ply]')
    const list = box.current
    if (!from || !list) return
    e.preventDefault()
    const target = cellAt(list, Number(from.dataset.ply) + (e.key === 'ArrowDown' ? 2 : -2))
    if (!target) return
    target.focus({ preventScroll: true })
    keepInView(list, target)
  }

  return (
    <aside
      aria-label="Moves"
      className={['flex min-h-0 flex-col overflow-hidden rounded-md border border-hairline bg-canvas', className].filter(Boolean).join(' ')}
    >
      <div className="flex h-10 flex-none items-center justify-between border-b border-hairline px-3 text-ui">
        <h2 className="font-medium text-ink">Moves</h2>
        <span className="text-muted tabular-nums">{`${fullMoves} moves`}</span>
      </div>
      <div ref={boxRef} className="scroll-y min-h-0 flex-1 pt-1 pb-2" onKeyDown={onKeyDown}>
        <ol className="list-none">
          {rows.map(row => {
            const key = [row.white, row.black].some(m => m && keyPlies.has(m.ply))
            return (
              <li key={row.number} className="grid h-7 grid-cols-[36px_minmax(0,1fr)_minmax(0,1fr)] items-center pr-2">
                <span className={`pr-2 text-right text-ui tabular-nums ${key ? 'font-medium text-ink' : 'text-muted'}`}>{`${row.number}.`}</span>
                {row.white ? <MoveCell {...cellState(props, row.white)} /> : <span />}
                {row.black ? <MoveCell {...cellState(props, row.black)} /> : <span />}
              </li>
            )
          })}
        </ol>
        {ending && <p className="px-3 py-2 text-small text-muted">{ending}</p>}
      </div>
    </aside>
  )
}
