import { useId, useMemo } from 'react'

import { formatAccuracy, formatEta, formatSwingShort, classLabel, refWithSymbol, resultLabel } from '../../lib/format'
import { levelRows, modelName } from '../../lib/levels'
import { gameMoveLine, type LinkContext } from '../../lib/moveLinks'
import { useScrollEdges } from '../../lib/useScrollEdges'
import type { Classification, GameReport, MoveReport, Side } from '../../types'
import { Badge } from '../Badge'
import { MoveText, type MoveTextProps } from '../MoveText'
import { QualityTable } from './QualityTable'
import { StreamNotice, type StreamNoticeProps } from './StreamNotice'

type Active = MoveTextProps['active']
type PlayLine = MoveTextProps['onPlayLine']

export interface OverviewProps {
  /** The finished report; null while the analysis is live. */
  report: GameReport | null
  /** An analysis with no report: the errors found so far and the time left. `stopped`: it was cancelled or failed,
   * so no summary is coming. */
  live: { analysedErrors: MoveReport[]; etaMs?: number; stopped?: 'cancelled' | 'error' } | null
  headers: Record<string, string>
  /** Memoised by the caller; the key moments and the summary resolve their move links against its skeleton. */
  context: LinkContext
  /** The footer primary "Start the review · 10...f6?": the first key moment, else the first error, else move 1. */
  startTarget: { ply: number; label: string } | null
  /** Set when the overview was opened over a move: the primary reads "Back to 19.Nxf6+??" instead. */
  returnTo: { ply: number; label: string } | null
  /** A move the overview names was clicked: it plays on the board and the overview stays open. */
  onPlayLine: PlayLine
  /** The footer primary was pressed: start the review, or go back to `returnTo`. */
  onStart: () => void
  onCycleClass: (side: Side, cls: Classification) => void
  active?: Active
  notice?: StreamNoticeProps | null
  /** False on the touch layouts: the bottom bar carries the primary there. */
  showFooter?: boolean
  /** False on coarse pointers and with single-key shortcuts off. */
  showHint?: boolean
  className?: string
}

const KICKER = 'text-micro text-muted uppercase'

/** The overview that replaces the explanation card at ply 0, or when it is opened over a move (spec §7.13): an ink
 * band with the opening and both accuracies, the key moments, the move-quality table, the coach's summary and a
 * footer with the way into the review. A live analysis shows what is known so far. Its layout answers its own width. */
export function Overview({
  report,
  live,
  headers,
  context,
  startTarget,
  returnTo,
  onPlayLine,
  onStart,
  onCycleClass,
  active,
  notice,
  showFooter = true,
  showHint = true,
  className,
}: OverviewProps) {
  const bodyRef = useScrollEdges('y')
  const id = useId()
  const total = context.skeleton[context.skeleton.length - 1]?.move_number ?? 0
  const opening = (report?.opening ?? headers.Opening ?? '').trim()
  const keyMoments = useMemo(
    () => (report ? report.key_moments.map(i => ({ move: report.moves[i], previous: report.moves[i - 1] })).filter(k => k.move) : []),
    [report],
  )
  const ending = report?.ending.trim() ?? ''
  const summary = report?.summary.trim() ?? ''
  const showEnding = !!ending && !summary.endsWith(ending)
  const levels = report ? levelRows(report) : null
  const primary = returnTo ? `Back to ${returnTo.label}` : startTarget ? `Start the review · ${startTarget.label}` : ''

  const rowProps = { context, onPlayLine, active }

  return (
    <section
      aria-label="Game overview"
      className={['@container/overview grid h-full min-h-0 grid-rows-[auto_auto_minmax(0,1fr)_auto]', className].filter(Boolean).join(' ')}
    >
      {notice && (
        <div className="row-start-1">
          <StreamNotice {...notice} />
        </div>
      )}

      <header className="row-start-2 flex min-h-22 flex-col gap-3 rounded-md bg-ink px-5 py-4 text-white @overview/overview:flex-row @overview/overview:items-center @overview/overview:justify-between">
        <div className="min-w-0">
          <p className="text-caption text-surface-strong">{`Overview · ${total} moves · ${resultLabel(headers.Result)}`}</p>
          <h2 className="text-title-md text-white">{opening || 'Game overview'}</h2>
        </div>
        {report ? (
          <div className="grid flex-none auto-cols-fr grid-flow-col gap-2">
            <div className="min-w-28 rounded-sm bg-canvas px-3 py-1.5">
              <p className="text-small font-medium whitespace-nowrap text-muted">White · accuracy</p>
              <p className="text-[24px] leading-7 text-ink tabular-nums">{formatAccuracy(report.white.accuracy)}</p>
            </div>
            <div className="min-w-28 rounded-sm bg-surface-dark-elevated px-3 py-1.5 shadow-[inset_0_0_0_1px_rgb(255_255_255/0.16)]">
              <p className="text-small font-medium whitespace-nowrap text-surface-strong">Black · accuracy</p>
              <p className="text-[24px] leading-7 text-white tabular-nums">{formatAccuracy(report.black.accuracy)}</p>
            </div>
          </div>
        ) : (
          <p className="flex-none text-ui text-surface-strong">{live?.stopped ? (live.stopped === 'cancelled' ? 'Cancelled' : 'Stopped') : 'Analysing…'}</p>
        )}
      </header>

      <div ref={bodyRef} className="scroll-y row-start-3 grid min-h-0 content-start gap-x-6 gap-y-6 pt-5 pb-4 @overview/overview:grid-cols-[minmax(0,1fr)_248px]">
        <section aria-labelledby={`${id}-key`} className="min-w-0">
          {report ? (
            <>
              <h3 id={`${id}-key`} className={KICKER}>
                Key moments
              </h3>
              {keyMoments.length ? (
                <ol className="mt-2">
                  {keyMoments.map(({ move, previous }) => (
                    <MomentRow key={move.ply} move={move} previous={previous} {...rowProps} />
                  ))}
                </ol>
              ) : (
                <p className="mt-2 text-ui text-body">No turning points — neither side made a serious mistake.</p>
              )}
            </>
          ) : (
            <>
              <p className="max-w-reading text-ui text-body">
                {live?.stopped
                  ? 'The analysis stopped before the end, so there is no summary or accuracy. The moves analysed so far stay readable.'
                  : `The summary, accuracy and key moments appear when Stockfish finishes${live?.etaMs !== undefined ? ` — about ${formatEta(live.etaMs)}` : ''}.`}
              </p>
              <h3 id={`${id}-key`} className={`${KICKER} mt-6`}>
                Mistakes found so far
              </h3>
              {live?.analysedErrors.length ? (
                <ol className="mt-2">
                  {live.analysedErrors.map(move => (
                    <MomentRow key={move.ply} move={move} {...rowProps} />
                  ))}
                </ol>
              ) : (
                <p className="mt-2 text-ui text-muted">None so far.</p>
              )}
            </>
          )}
        </section>

        <section aria-labelledby={`${id}-quality`} className="min-w-0">
          <h3 id={`${id}-quality`} className={`${KICKER} mb-2`}>
            Move quality
          </h3>
          <QualityTable report={report} onCycleClass={onCycleClass} />
        </section>

        {report && (summary || showEnding) && (
          <section aria-labelledby={`${id}-summary`} className="min-w-0 @overview/overview:col-span-2">
            <h3 id={`${id}-summary`} className={KICKER}>
              Coach's summary
            </h3>
            {summary && (
              <p className="mt-2 max-w-reading text-reading text-body text-pretty">
                <MoveText text={summary} context={context} onPlayLine={onPlayLine} active={active} />
              </p>
            )}
            {showEnding && (
              <>
                <h3 className={`${KICKER} mt-4`}>Result</h3>
                <p className="mt-2 max-w-reading text-reading text-body text-pretty">{ending}</p>
              </>
            )}
          </section>
        )}

        {report && levels && (
          <section aria-labelledby={`${id}-levels`} className="min-w-0 @overview/overview:col-span-2">
            <h3 id={`${id}-levels`} className={KICKER}>
              Player levels
            </h3>
            <p className="mt-2 max-w-reading text-ui text-body">
              {`When an explanation says “players at your level” (or your opponent’s), it means players rated like that side${modelName(report) ? `, as the ${modelName(report)} human model predicts them` : ''}:`}
            </p>
            <ul className="mt-2 max-w-reading text-ui text-body">
              {levels.map(row => (
                <li key={row.side}>
                  <span className="font-medium text-ink">{row.name}</span>: {row.text}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>

      {showFooter && (
        <footer className="row-start-4 flex min-h-15 items-start gap-4 pt-3 shadow-[inset_0_1px_0_var(--color-hairline)]">
          {primary && (
            <button type="button" className="btn btn-primary" onClick={onStart}>
              {primary}
            </button>
          )}
          {showHint && <p className="hidden self-center text-ui text-muted @min-[600px]/overview:block">N jumps between mistakes · ? lists all shortcuts</p>}
        </footer>
      )}
    </section>
  )
}

interface MomentRowProps {
  move: MoveReport
  /** The move before it: its threat is what this move faced. */
  previous?: MoveReport
  context: LinkContext
  onPlayLine: PlayLine
  active?: Active
}

/** One key moment: its badge, a link that plays the move on the board, what kind of move it was, how the eval swung, and the
 * move's own headline with its moves as links. The full text, never an ellipsis. */
function MomentRow({ move, previous, context, onPlayLine, active }: MomentRowProps) {
  const momentContext = useMemo<LinkContext>(() => ({ skeleton: context.skeleton, current: move, previous }), [context.skeleton, move, previous])
  const line = useMemo(() => gameMoveLine(context.skeleton, move.ply), [context.skeleton, move.ply])
  const shown = !!active && !!line && active.line.startPly === line.startPly && active.line.steps[0]?.uci === line.steps[0]?.uci && active.index === 0
  return (
    <li className="grid grid-cols-[18px_minmax(0,1fr)] gap-x-3 border-t border-hairline py-3 first:border-t-0">
      <span className="mt-[3px]">
        <Badge cls={move.classification} />
      </span>
      <div className="min-w-0">
        <p className="flex flex-wrap items-baseline gap-x-2 text-label">
          {line ? (
            <button
              type="button"
              className="mv"
              aria-label={`Show ${move.ref} on the board`}
              aria-current={shown ? 'step' : undefined}
              onClick={e => onPlayLine(line, 0, e.currentTarget)}
            >
              {refWithSymbol(move)}
            </button>
          ) : (
            <span>{refWithSymbol(move)}</span>
          )}
          <span className="text-ui font-normal text-muted">{move.tags?.includes('hard-find') ? `${classLabel(move)} · hard to find` : classLabel(move)}</span>
          <span className="ml-auto text-ui font-normal text-muted tabular-nums">{formatSwingShort(move)}</span>
        </p>
        <p className="text-ui-relaxed text-body">
          <MoveText text={move.short} context={momentContext} onPlayLine={onPlayLine} active={active} />
        </p>
      </div>
    </li>
  )
}
