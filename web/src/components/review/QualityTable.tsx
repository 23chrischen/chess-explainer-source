import { ORDER, classStyle } from '../../lib/classification'
import { countLabel } from '../../lib/navigation'
import { gameRating } from '../../lib/performance'
import type { Classification, GameReport, PlayerSummary, Side } from '../../types'
import { Badge } from '../Badge'
import { GameRating } from './GameRating'

export interface QualityTableProps {
  /** The finished report; without it (a live analysis) the table is a skeleton of the same shape. */
  report: GameReport | null
  /** A count was selected: go to that player's next move of that class. */
  onCycleClass: (side: Side, cls: Classification) => void
}

const SIDES: Side[] = ['white', 'black']

const CELL = 'text-right align-middle tabular-nums'

function avgLoss(player: PlayerSummary): string {
  return player.acpl === null || player.acpl === undefined ? '–' : String(Math.round(player.acpl))
}

/** Move quality for both players (spec §7.14): each player's game rating, the average centipawn loss and one row per class. A non-zero count
 * is a link-styled button that steps through that player's moves of the class; a zero is a muted dash. */
export function QualityTable({ report, onCycleClass }: QualityTableProps) {
  if (!report) return <QualitySkeleton />

  return (
    <div>
      <table className="w-full table-fixed border-collapse text-ui">
        <colgroup>
          <col />
          <col className="w-14" />
          <col className="w-14" />
        </colgroup>
        <thead>
          <tr className="h-5 text-small font-medium text-muted">
            <td>
              <span className="sr-only">Move class</span>
            </td>
            <th scope="col" className="text-right font-medium">
              White
            </th>
            <th scope="col" className="text-right font-medium">
              Black
            </th>
          </tr>
        </thead>
        <tbody>
          <tr className="h-7">
            <th scope="row" className="text-left font-normal text-ink">
              Game rating
            </th>
            {SIDES.map(side => {
              const estimate = gameRating(report, side)
              return (
                <td key={side} className={CELL}>
                  {estimate ? (
                    <GameRating estimate={estimate} who={side === 'white' ? 'White' : 'Black'} />
                  ) : (
                    <span className="text-muted">–</span>
                  )}
                </td>
              )
            })}
          </tr>
          <tr className="h-7 border-t border-hairline">
            <th scope="row" className="text-left font-normal text-ink">
              Avg. loss (cp)
            </th>
            {SIDES.map(side => (
              <td key={side} className={`${CELL} font-medium text-ink`}>
                {avgLoss(report[side])}
              </td>
            ))}
          </tr>
          {ORDER.map(cls => (
            <tr key={cls} className={`h-7 border-t ${cls === 'inaccuracy' ? 'border-ink' : 'border-hairline'}`}>
              <th scope="row" className="text-left font-normal text-ink">
                <span className="flex items-center gap-2">
                  <Badge cls={cls} />
                  {classStyle(cls).label}
                </span>
              </th>
              {SIDES.map(side => {
                const count = report[side].counts?.[cls] ?? 0
                return (
                  <td key={side} className={CELL}>
                    {count > 0 ? (
                      <button type="button" className="mv" aria-label={countLabel(side, cls, count)} onClick={() => onCycleClass(side, cls)}>
                        {count}
                      </button>
                    ) : (
                      <>
                        <span aria-hidden="true" className="text-muted">
                          –
                        </span>
                        <span className="sr-only">0</span>
                      </>
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-small text-muted">Select a count to step through those moves.</p>
    </div>
  )
}

/** The table before the report exists: a bar per row, the same rhythm as the rows it stands for. */
function QualitySkeleton() {
  return (
    <div aria-hidden="true">
      {ORDER.map(cls => (
        <div key={cls} className="flex h-7 items-center">
          <div className="h-3 w-full rounded-sm bg-surface-strong" />
        </div>
      ))}
    </div>
  )
}
