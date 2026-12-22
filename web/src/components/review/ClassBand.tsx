import type { CSSProperties, ReactNode } from 'react'

import { classStyle } from '../../lib/classification'
import { classLabel, formatSwing, refWithSymbol, winChanceText } from '../../lib/format'
import type { MoveReport, MoveSkeleton, Perspective } from '../../types'
import { Badge } from '../Badge'
import { Icon } from '../Icon'
import type { PendingInfo } from './PendingBody'

export interface ClassBandProps {
  /** The analysed move; without it the band shows the pending treatment. */
  move: MoveReport | undefined
  skeleton: MoveSkeleton
  /** "Key moment 2 of 4": only for a move that is one. */
  keyMoment: { n: number; of: number } | null
  /** The reader's side: the win chance then reads "Your win chance". */
  perspective: Perspective
  pending?: PendingInfo | null
  /** The findability label ("Better 6...Qg5 · found by 11%"). It takes the place of "Key moment 2 of 4", which the
   * key-moment rail already shows. */
  chip?: ReactNode
  className?: string
}

const BASE = 'grid min-h-18 grid-cols-[32px_minmax(0,1fr)] items-center gap-x-3 rounded-md px-4 py-3'
const ROW = 'flex flex-wrap items-baseline justify-between gap-x-3'

/** The class band at the top of the explanation card (spec §7.10): a full class-colour band for notable moves, a
 * hollow coral one for a miss, a hairline one for quiet moves and the pending treatment for a move not analysed. */
export function ClassBand({ move, skeleton, keyMoment, perspective, pending, chip, className }: ClassBandProps) {
  if (!move) return <PendingBand skeleton={skeleton} pending={pending} className={className} />

  const style = classStyle(move.classification, move.label)
  const fill = style.band === 'fill'
  const hollow = style.band === 'hollow'
  const win = winChanceText(move, perspective)

  const treatment = fill
    ? ''
    : hollow
      ? 'bg-canvas text-ink shadow-[inset_0_0_0_2px_var(--color-coral)]'
      : 'bg-canvas text-ink shadow-[inset_0_0_0_1px_var(--color-hairline)]'
  const css: CSSProperties | undefined = fill ? { background: style.bg, color: style.fg } : undefined

  return (
    <header className={[BASE, 'relative', treatment, className].filter(Boolean).join(' ')} style={css}>
      <Badge cls={move.classification} size={32} halo={fill} />
      <div className="min-w-0">
        <div className={`${ROW} text-label`}>
          <span>
            <span className={hollow ? 'text-coral' : undefined}>{classLabel(move)}</span>
            {' · '}
            <span className="font-normal tabular-nums">{refWithSymbol(move)}</span>
          </span>
          <span className="text-ui whitespace-nowrap tabular-nums">{formatSwing(move)}</span>
        </div>
        <div className={`${ROW} mt-0.5 text-ui tabular-nums ${fill ? '' : 'text-muted'}`}>
          {chip ? (
            <span className="flex min-w-0 items-center">
              {keyMoment && <span className="sr-only">{`Key moment ${keyMoment.n} of ${keyMoment.of}. `}</span>}
              {chip}
            </span>
          ) : (
            keyMoment && <span className="font-medium whitespace-nowrap">{`Key moment ${keyMoment.n} of ${keyMoment.of}`}</span>
          )}
          <span className="ml-auto whitespace-nowrap">
            <span aria-hidden="true">{win.visible}</span>
            <span className="sr-only">{win.spoken}</span>
          </span>
        </div>
      </div>
    </header>
  )
}

function PendingBand({ skeleton, pending, className }: { skeleton: MoveSkeleton; pending?: PendingInfo | null; className?: string }) {
  const state = pending?.state ?? 'waiting'
  const analysing = state === 'analysing'
  const title = analysing ? 'Analysing now' : state === 'stopped' ? 'Not analysed' : 'Not analysed yet'
  const detail = analysing ? `Stockfish is on ${skeleton.ref}` : state === 'waiting' && pending?.frontierRef ? `Stockfish is on ${pending.frontierRef}` : ''

  return (
    <header className={[BASE, 'bg-canvas text-ink shadow-[inset_0_0_0_1px_var(--color-hairline)]', className].filter(Boolean).join(' ')}>
      <span
        aria-hidden="true"
        className="grid size-8 place-items-center rounded-full text-ink shadow-[inset_0_0_0_1.5px_var(--color-border-strong)]"
      >
        {analysing && <Icon name="spinner" size={16} />}
      </span>
      <div className="min-w-0">
        <div className={`${ROW} text-label`}>
          <span>
            {title}
            {' · '}
            <span className="font-normal tabular-nums">{skeleton.ref}</span>
          </span>
        </div>
        <div className={`${ROW} mt-0.5 min-h-5 text-ui text-muted`}>{detail && <span>{detail}</span>}</div>
      </div>
    </header>
  )
}
