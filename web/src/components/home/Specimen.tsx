import { useEffect, useMemo, useState } from 'react'

import { classStyle } from '../../lib/classification'
import { fetchSample } from '../../lib/samples'
import type { LinkContext, ResolvedLine } from '../../lib/moveLinks'
import type { GameReport, MoveReport } from '../../types'
import { Badge } from '../Badge'
import { Icon } from '../Icon'
import { MoveText } from '../MoveText'

/** The Opera Game's 16.Qb8+!!, the real explanation Home shows as a specimen. */
const SPECIMEN = { id: 'opera', ply: 31, byline: 'Morphy, Paris 1858' } as const

/** What the specimen reads before `samples/opera.json` has loaded: the same words, without links. */
const FALLBACK = {
  ref: '16.Qb8+!!',
  short: 'White sacrifices the queen to force mate: 16...Nxb8 17.Rd8#.',
  long: '16.Qb8+ starts a forced mate in 2: 16.Qb8+ Nxb8 17.Rd8#. The point is deflection: taking on b8 pulls the knight off d7, opening the line for the rook to reach d8. Now White has a forced mate in 1 (#1).',
}

/** Where a click on the specimen goes: the Opera Game in the review, at `ply`. `preview` is set when the clicked move
 * is not one of the game's own and its line should start playing on mount. */
export interface SpecimenTarget {
  ply: number
  preview?: { line: ResolvedLine; index: number }
}

/** Loads the Opera Game when the browser is idle, so the specimen's moves become links without delaying first paint. */
function useSpecimenReport(): GameReport | null {
  const [report, setReport] = useState<GameReport | null>(null)
  useEffect(() => {
    let cancelled = false
    const load = () => {
      void fetchSample(SPECIMEN.id).then(loaded => {
        if (!cancelled) setReport(loaded)
      })
    }
    if (typeof window.requestIdleCallback === 'function') {
      const handle = window.requestIdleCallback(load, { timeout: 2000 })
      return () => {
        cancelled = true
        window.cancelIdleCallback(handle)
      }
    }
    const handle = window.setTimeout(load, 200) // Safari has no requestIdleCallback
    return () => {
      cancelled = true
      window.clearTimeout(handle)
    }
  }, [])
  return report
}

export interface SpecimenProps {
  /** Overrides the Opera Game the specimen loads for itself at idle (until it arrives the text shows without links). */
  report?: GameReport | null
  onOpen: (target: SpecimenTarget) => void
  className?: string
}

/** A real explanation as a cream callout (spec §7.21): its blue moves jump into the game, or play their line. */
export function Specimen({ report: given, onOpen, className }: SpecimenProps) {
  const loaded = useSpecimenReport()
  const report = given ?? loaded
  const move: MoveReport | undefined = report?.moves.find(m => m.ply === SPECIMEN.ply)
  const context = useMemo<LinkContext | null>(
    () => (report && move ? { skeleton: report.moves, current: move, previous: report.moves[SPECIMEN.ply - 2] } : null),
    [report, move],
  )
  const short = move?.short ?? FALLBACK.short
  const long = move?.long ?? FALLBACK.long
  const ref = move ? `${move.ref}${move.symbol}` : FALLBACK.ref

  const links = (text: string) =>
    context ? (
      <MoveText
        text={text}
        context={context}
        mode="jump"
        onJumpToPly={ply => onOpen({ ply })}
        onPlayLine={(line, index) => onOpen({ ply: SPECIMEN.ply, preview: { line, index } })}
      />
    ) : (
      text
    )

  return (
    <div role="group" aria-label="An example explanation" className={['on-color max-w-[520px] rounded-md bg-cream p-6', className].filter(Boolean).join(' ')}>
      <p className="flex items-center gap-2.5 text-ui text-muted">
        <Badge cls="brilliant" size={28} />
        <span>
          <b className="font-medium text-ink">{classStyle('brilliant').label}</b> · {ref} — {SPECIMEN.byline}
        </span>
      </p>
      <p className="mt-3 text-title-md text-pretty text-ink">{links(short)}</p>
      <p className="mt-2 text-ui-relaxed text-body">{links(long)}</p>
      <p className="mt-4 flex items-start gap-2 text-ui text-muted">
        <Icon name="arrow-right" size={16} className="mt-0.5 shrink-0 text-ink" />
        Select a blue move to play the line on the board.
      </p>
    </div>
  )
}
