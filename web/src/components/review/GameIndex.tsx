import { EvalGraph, type EvalGraphProps } from '../EvalGraph'
import { KeyMomentRail, type KeyMomentRailProps } from './KeyMomentRail'

export interface GameIndexProps extends Omit<EvalGraphProps, 'className'> {
  /** The key-moment rail under the graph. Leave it out at ply 0, while the overview is open, and wherever the rail
   * sits in its own row (the touch layouts render `KeyMomentRail` separately). */
  rail?: KeyMomentRailProps | null
  className?: string
}

/** The graph's header: what it shows, and the key to its two areas. */
function GraphHeader() {
  return (
    <div className="flex h-6 items-center justify-between">
      <h2 className="text-ui font-medium text-ink">Winning chances</h2>
      <p className="flex items-center gap-1.5 text-small text-muted" aria-hidden="true">
        <span className="size-2.5 rounded-xs border border-border-strong bg-canvas" />
        White
        <span className="ml-1.5 size-2.5 rounded-xs bg-ink" />
        Black
      </p>
    </div>
  )
}

/** Where the game stands and where it turned (spec §7.18): a header with the key to the areas, the winning-chances
 * graph and, on the desktop workspace, the key-moment rail. */
export function GameIndex({ rail, className, ...graph }: GameIndexProps) {
  return (
    <div className={['flex min-w-0 flex-col', className].filter(Boolean).join(' ')}>
      <GraphHeader />
      <EvalGraph className="mt-2" {...graph} />
      {rail && <KeyMomentRail className="mt-3" {...rail} />}
    </div>
  )
}
