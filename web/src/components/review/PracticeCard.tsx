import { scoreLine, type PracticeState } from '../../lib/practice'
import type { Perspective } from '../../types'

export interface PracticeCardProps {
  state: PracticeState
  perspective: Perspective
  onShowAnswer: () => void
  onNext: () => void
  /** Leave practice for the explanation of the game's move. */
  onExplain: (ply: number) => void
  onStop: () => void
  onRestart: () => void
}

const side = (color: 'white' | 'black') => (color === 'white' ? 'White' : 'Black')

/** The card that takes the explanation's place in practice mode: which position, what to find, and the verdict on the
 * move the reader played on the board. */
export function PracticeCard({ state, perspective, onShowAnswer, onNext, onExplain, onStop, onRestart }: PracticeCardProps) {
  const total = state.puzzles.length
  const header = (label: string, stop = true) => (
    <div className="flex min-h-9 items-baseline justify-between gap-3">
      <p className="text-ui text-muted">{label}</p>
      {stop && (
        <button type="button" className="btn btn-secondary btn-sm" onClick={onStop}>
          Stop practice
        </button>
      )}
    </div>
  )

  if (state.done) {
    return (
      <article aria-label="Practice finished" className="pt-1">
        {header('Practice', false)}
        <h2 className="mt-3 text-title-lg text-ink text-pretty">Practice done</h2>
        <p className="mt-3 max-w-reading text-reading text-body" role="status">
          {scoreLine(state.results)}
        </p>
        <p className="mt-5 flex flex-wrap gap-3">
          <button type="button" className="btn btn-primary" onClick={onRestart}>
            Practise again
          </button>
          <button type="button" className="btn btn-secondary" onClick={onStop}>
            Back to the overview
          </button>
        </p>
      </article>
    )
  }

  const puzzle = state.puzzles[state.at]
  const status = state.status
  const last = state.at === total - 1
  const answered = status.kind === 'solved' || status.kind === 'shown'

  return (
    <article aria-label={`Practice position ${state.at + 1} of ${total}`} className="pt-1">
      {header(`Practice · ${state.at + 1} of ${total}`)}
      <h2 className="mt-3 text-title-lg text-ink text-pretty">
        {status.kind === 'solved' ? (
          status.best ? (
            <>
              <span className="mv-self">{status.tried.ref}</span> is the best move.
            </>
          ) : (
            <>
              <span className="mv-self">{status.tried.ref}</span> is a good move too.
            </>
          )
        ) : status.kind === 'shown' ? (
          <>
            The best move was <span className="mv-self">{puzzle.best.ref}</span>.
          </>
        ) : (
          <>
            Find a better move than <span className="mv-self">{puzzle.played}</span>
          </>
        )}
      </h2>
      <p className="mt-3 max-w-reading text-reading text-body text-pretty" role="status">
        {status.kind === 'trying' && !status.note && `${perspective === puzzle.color ? `You are ${side(puzzle.color)}` : `${side(puzzle.color)} to play`}. Play your move on the board.`}
        {status.kind === 'trying' && status.note?.kind === 'game' && `${status.note.ref} is the move played in the game. Try another move.`}
        {status.kind === 'trying' && status.note?.kind === 'worse' && `${status.note.ref} ${status.note.sentence}. Try another move.`}
        {status.kind === 'checking' && `Checking ${status.tried.ref}…`}
        {status.kind === 'solved' && !status.best && `The engine's top move was ${puzzle.best.ref}.`}
        {status.kind === 'solved' && status.best && !state.wrong && 'On the first try.'}
        {status.kind === 'shown' && `In the game, ${puzzle.played} was played instead.`}
      </p>
      <p className="mt-5 flex flex-wrap gap-3">
        {answered ? (
          <>
            <button type="button" className="btn btn-primary" onClick={onNext}>
              {last ? 'See your score' : 'Next position'}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => onExplain(puzzle.ply)}>
              {`Why ${puzzle.played} was ${puzzle.classification === 'blunder' ? 'a blunder' : puzzle.classification === 'miss' ? 'a miss' : 'a mistake'}`}
            </button>
          </>
        ) : (
          <button type="button" className="btn btn-secondary" onClick={onShowAnswer} disabled={status.kind === 'checking'}>
            Show the answer
          </button>
        )}
      </p>
    </article>
  )
}
