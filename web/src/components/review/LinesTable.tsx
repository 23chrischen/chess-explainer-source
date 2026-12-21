import { Fragment, useMemo } from 'react'

import { BRUSHES } from '../../lib/boardTheme'
import { passTurn } from '../../lib/chess'
import { evalAfter, evalBefore } from '../../lib/format'
import { lineFromUcis, lineNotation, refAt, type ResolvedLine } from '../../lib/moveLinks'
import type { MoveReport, MoveSkeleton } from '../../types'
import type { MoveTextProps } from '../MoveText'

/** Lines longer than this show their first moves and a "+n" button that plays the whole line (the server ends most
 * lines once their point is made, well inside this). */
const MAX_PLIES = 10

type Active = MoveTextProps['active']
type PlayLine = MoveTextProps['onPlayLine']

export interface LinesTableProps {
  move: MoveReport
  /** Every move of the game: the lines are built against it. */
  skeleton: MoveSkeleton[]
  /** The move was an inaccuracy, mistake, miss or blunder. */
  isError: boolean
  active?: Active
  onPlayLine: PlayLine
  className?: string
}

interface LineRow {
  id: 'better' | 'punish' | 'threat' | 'expected' | 'likely'
  label: string
  /** The arrow's brush colour on the board; undefined for a line that has no arrow. */
  color?: string
  line: ResolvedLine
  eval?: string
}

/** The rows of the table, in order (spec §7.11): Better, Punished by, Threat for an error; otherwise Better (when
 * the engine preferred another move), Threat, Expected. Lines that cannot be replayed are left out. */
function lineRows(move: MoveReport, skeleton: MoveSkeleton[], isError: boolean): LineRow[] {
  const rows: Record<LineRow['id'], LineRow | null> = { better: null, punish: null, threat: null, expected: null, likely: null }

  if (move.best_move && move.best_line_uci?.length) {
    rows.better = {
      id: 'better',
      label: 'Better',
      color: BRUSHES.better.color,
      line: lineFromUcis(move.fen_before, move.ply, move.best_line_uci, 'better', move.ref, skeleton),
      eval: move.better_eval ?? evalBefore(move),
    }
  }
  if (move.line_uci?.length) {
    const line = lineFromUcis(move.fen_after, move.ply + 1, move.line_uci, 'reply', move.ref, skeleton)
    if (isError) rows.punish = { id: 'punish', label: 'Punished by', color: BRUSHES.punish.color, line, eval: evalAfter(move) }
    else rows.expected = { id: 'expected', label: 'Expected', line, eval: evalAfter(move) }
  }
  if (move.threat_uci?.length) {
    rows.threat = {
      id: 'threat',
      label: 'Threat',
      color: BRUSHES.threat.color,
      line: lineFromUcis(passTurn(move.fen_after), move.ply + 2, move.threat_uci, 'threat', move.ref, skeleton),
    }
  }

  // The line people at the model's rating would play, when it differs from the engine's and is nearly as good.
  if (move.human_line_uci?.length) {
    rows.likely = {
      id: 'likely',
      label: 'Likely',
      line: lineFromUcis(move.fen_after, move.ply + 1, move.human_line_uci, 'line', move.ref, skeleton),
    }
  }

  const order: LineRow['id'][] = isError ? ['better', 'punish', 'likely', 'threat'] : ['better', 'threat', 'expected', 'likely']
  return order.map(id => rows[id]).filter((row): row is LineRow => !!row && row.line.steps.length > 0)
}

/** The engine's lines for a move as a table of rows (spec §7.11): a colour-keyed arrow swatch, what the line is,
 * its moves as links and the eval it reaches. Pinned under the card's scroll area. */
export function LinesTable({ move, skeleton, isError, active, onPlayLine, className }: LinesTableProps) {
  const rows = useMemo(() => lineRows(move, skeleton, isError), [move, skeleton, isError])
  if (!rows.length) return null

  return (
    <dl className={['border-t border-hairline', className].filter(Boolean).join(' ')}>
      {rows.map(row => (
        <div
          key={row.id}
          className="grid grid-cols-[88px_minmax(0,1fr)] gap-x-3 border-b border-hairline py-2.5 text-ui last:border-b-0 md:grid-cols-[20px_88px_minmax(0,1fr)_auto]"
        >
          <dt className="col-start-1 row-start-1 flex flex-col items-start gap-1 self-start font-medium text-ink md:col-span-2 md:flex-row md:items-center md:gap-3">
            {row.color ? <Swatch color={row.color} /> : <span className="hidden w-5 flex-none md:block" aria-hidden="true" />}
            <span className="md:w-22">{row.label}</span>
          </dt>
          <dd className="col-start-2 row-span-2 row-start-1 min-w-0 md:col-start-3 md:row-span-1">
            <LineMoves line={row.line} active={active} onPlayLine={onPlayLine} />
          </dd>
          {row.eval && (
            <dd className="col-start-1 row-start-2 text-small text-muted tabular-nums md:col-start-4 md:row-start-1 md:text-ui">{row.eval}</dd>
          )}
        </div>
      ))}
    </dl>
  )
}

/** The arrow as it is drawn on the board, in the brush colour: the key to the board's arrows. */
function Swatch({ color }: { color: string }) {
  return (
    <svg width="20" height="10" viewBox="0 0 20 10" className="flex-none" aria-hidden="true" focusable="false">
      <path d="M1 5h12" stroke={color} strokeWidth="2.5" strokeLinecap="round" />
      <path d="M12 1l6 4-6 4z" fill={color} />
    </svg>
  )
}

export interface LineMovesProps {
  line: ResolvedLine
  active?: Active
  onPlayLine: PlayLine
}

/** The state of step `k` of `line` while `active` is previewed: the move on the board is the current one and the
 * earlier moves of the same run are its trail. Either line may be a prefix of the other. */
function stepState(line: ResolvedLine, active: Active, k: number): 'current' | 'trail' | undefined {
  if (!active || active.line.startFen !== line.startFen) return undefined
  const shared = Math.min(line.steps.length, active.line.steps.length)
  for (let i = 0; i < shared; i++) if (line.steps[i].uci !== active.line.steps[i].uci) return undefined
  if (k === active.index) return 'current'
  return k < active.index ? 'trail' : undefined
}

/** One line of moves: a single `.mv-run` with the first move numbered, at most ten plies, then "+n" when the line
 * goes on. Every move previews the line up to itself. */
export function LineMoves({ line, active, onPlayLine }: LineMovesProps) {
  const names = lineNotation(line.startPly, line.steps)
  const shown = Math.min(names.length, MAX_PLIES)
  const more = names.length - shown
  const buttons = names.slice(0, shown).map((text, k) => {
    const state = stepState(line, active, k)
    return (
      <button
        key={k}
        type="button"
        className="mv"
        data-state={state === 'trail' ? 'trail' : undefined}
        aria-current={state === 'current' ? 'step' : undefined}
        aria-label={`Show ${refAt(line.startPly + k, line.steps[k].san)} on the board`}
        onClick={e => onPlayLine(line, k, e.currentTarget)}
      >
        {text}
      </button>
    )
  })
  const last = shown - 1

  return (
    <>
      {last > 0 && (
        <span className="mv-run">
          {buttons.slice(0, last).map((button, k) => (
            <Fragment key={k}>
              {button}{' '}
            </Fragment>
          ))}
        </span>
      )}
      <span className="whitespace-nowrap">{buttons[last]}</span>
      {more > 0 && (
        <>
          {' '}
          <button
            type="button"
            className="mv-more"
            aria-label={`Play the whole line on the board, ${names.length} moves`}
            onClick={e => onPlayLine(line, line.steps.length - 1, e.currentTarget)}
          >
            {`+${more}`}
          </button>
        </>
      )}
    </>
  )
}
