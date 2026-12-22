import { isError } from '../../lib/classification'
import type { LinkContext } from '../../lib/moveLinks'
import { useScrollEdges } from '../../lib/useScrollEdges'
import { STYLE_OPTIONS, adviceFor, type AdviceSettings } from '../../lib/findable'
import { SAID_BY_CHIP, findChip } from '../../lib/findChip'
import type { MoveReport, MoveSkeleton, Perspective, PlayerRating } from '../../types'
import { MoveText, type MoveTextProps } from '../MoveText'
import { ClassBand } from './ClassBand'
import { FindChip } from './FindChip'
import { LinesTable } from './LinesTable'
import { TagChip } from './TagChip'
import { PendingBody, type PendingInfo } from './PendingBody'
import { StreamNotice, type StreamNoticeProps } from './StreamNotice'

export interface ExplanationCardProps {
  /** The analysed move; undefined while Stockfish has not reached it (see `pending`). */
  move: MoveReport | undefined
  /** The move as the game has it: names the card before the move is analysed. */
  skeleton: MoveSkeleton
  /** Memoised by the caller (linkify is memoised on it). `current` and `previous` should be this move and the one before. */
  context: LinkContext
  keyMoment: { n: number; of: number } | null
  perspective: Perspective
  /** The line being previewed and the move of it on the board, so the links show it. */
  active?: MoveTextProps['active']
  onPlayLine: MoveTextProps['onPlayLine']
  /** Pointing at a square named in the text circles it on the board. */
  onSquares?: MoveTextProps['onSquares']
  /** Set when `move` is undefined: why there is no explanation yet. */
  pending: PendingInfo | null
  /** Jumps to the latest analysed move (pending cards). Without it the button is hidden. */
  onLatest?: () => void
  notice: StreamNoticeProps | null
  /** The reader's advice settings and how to change them, for the findability label and its panel. `model` names the
   * human model ("Maia-3"). */
  advice?: { settings: AdviceSettings; onOpen: () => void; ratings?: { white: PlayerRating; black: PlayerRating } | null; model?: string }
  /** A move the reader tried on the board: the written explanation shows only when `shown` (the class band and the
   * engine's lines always do). */
  explain?: { shown: boolean; onToggle: () => void }
  className?: string
}

/** The findability label for a move, with what its panel needs; null when there is nothing human to say. */
function chipFor(move: MoveReport | undefined, perspective: Perspective, advice: ExplanationCardProps['advice']) {
  if (!move || !advice) return null
  const chip = findChip(move, advice.settings, perspective)
  if (!chip) return null
  const rated = !!move.better || !!advice.ratings?.[move.color]
  const style = move.better ? (STYLE_OPTIONS.find(o => o.value === advice.settings.style)?.label ?? '') : ''
  const basis = rated ? { ...adviceFor(move, advice.settings, perspective, advice.ratings), style } : null
  return <FindChip key={move.ply} chip={chip} basis={basis} model={advice.model ?? ''} onChange={advice.onOpen} />
}

/** Shows or hides the written explanation of a move tried on the board. */
function ExplainToggle({ shown, onToggle }: { shown: boolean; onToggle: () => void }) {
  return (
    <p className={shown ? 'mt-4' : ''}>
      <button type="button" className="btn btn-secondary btn-sm" aria-pressed={shown} onClick={onToggle}>
        {shown ? 'Hide explanation' : 'Explain this move'}
      </button>
    </p>
  )
}

/** The headline's size follows its length (spec §2.5): 28/36 up to 64 characters, 24/32 up to 120, 20/28 beyond;
 * on a phone 24/32 up to 64 and 20/28 beyond. */
function headlineSize(short: string): string {
  if (short.length <= 64) return 'text-title-lg md:text-headline'
  if (short.length <= 120) return 'text-title-md md:text-title-lg'
  return 'text-title-md'
}

/** The explanation of one move: the class band, a scrolling body (opening, headline, long text, tags) and the
 * engine's lines pinned below it (spec §7.9). On the fixed workspace the card fills the height it is given and the
 * body scrolls; where the page scrolls it takes its natural height and nothing scrolls inside. */
export function ExplanationCard({
  move,
  skeleton,
  context,
  keyMoment,
  perspective,
  active,
  onPlayLine,
  onSquares,
  pending,
  onLatest,
  notice,
  advice,
  explain,
  className,
}: ExplanationCardProps) {
  const bodyRef = useScrollEdges('y')
  const opening = move?.opening && move.opening !== context.previous?.opening ? move.opening : ''
  const chip = chipFor(move, perspective, advice)
  const tags = (move?.tags ?? []).filter(tag => !(chip && SAID_BY_CHIP.has(tag)))

  return (
    <article
      aria-label={`Explanation of ${skeleton.ref}`}
      className={['grid h-full min-h-0 grid-rows-[auto_auto_minmax(0,1fr)_auto]', className].filter(Boolean).join(' ')}
    >
      {notice && (
        <div className="row-start-1">
          <StreamNotice {...notice} />
        </div>
      )}
      <ClassBand
        className="row-start-2"
        move={move}
        skeleton={skeleton}
        keyMoment={keyMoment}
        perspective={perspective}
        pending={pending}
        chip={chip}
      />
      {/* Keyed by ply so a new move starts at the top of its text. */}
      <div key={skeleton.ply} ref={bodyRef} className="scroll-y row-start-3 min-h-0 pt-5 pb-4">
        {move && explain && !explain.shown ? (
          <ExplainToggle shown={false} onToggle={explain.onToggle} />
        ) : move ? (
          <>
            {opening && <p className="mb-2 text-ui text-muted">{`Opening · ${opening}`}</p>}
            <h2 className={`${headlineSize(move.short)} text-ink text-pretty`}>
              <MoveText text={move.short} context={context} onPlayLine={onPlayLine} active={active} />
            </h2>
            {move.long && (
              <p className="mt-4 max-w-reading text-reading text-body text-pretty">
                <MoveText text={move.long} context={context} onPlayLine={onPlayLine} active={active} onSquares={onSquares} />
              </p>
            )}
            {tags.length > 0 && (
              <ul className="mt-4 flex flex-wrap gap-2">
                {tags.slice(0, 4).map(tag => (
                  <TagChip key={tag} tag={tag} />
                ))}
              </ul>
            )}
            {explain && <ExplainToggle shown onToggle={explain.onToggle} />}
          </>
        ) : (
          <PendingBody skeletonMove={skeleton} {...(pending ?? { state: 'waiting' })} onLatest={onLatest} />
        )}
      </div>
      {move && <LinesTable className="row-start-4" move={move} skeleton={context.skeleton} isError={isError(move.classification)} active={active} onPlayLine={onPlayLine} />}
    </article>
  )
}
