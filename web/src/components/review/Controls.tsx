import { Icon } from '../Icon'

export interface ControlsProps {
  /** At ply 0 (the overview): first and previous are disabled. */
  atStart: boolean
  /** At the last ply: next and last are disabled. */
  atEnd: boolean
  onFirst(): void
  onPrev(): void
  onNext(): void
  onLast(): void
  /** The next error after the current ply; null when there is none, and the button then reads "Back to overview". */
  nextMistake: { ref: string; ply: number; kind?: 'mistake' | 'keyMoment' } | null
  onNextMistake(): void
  arrowsOn: boolean
  onToggleArrows(): void
  /** Plan marks: what the text points at (arrows, circles, shaded squares). */
  plansOn: boolean
  onTogglePlans(): void
  onFlip(): void
  /** Ply 0: the overview already shows the way in, so the button is hidden. */
  hideNextMistake: boolean
}

/** The stage's controls row on desktop (64px): step buttons, the jump to the next mistake, arrows and flip.
 * In a preview the line preview strip takes this slot. */
export function Controls({
  atStart,
  atEnd,
  onFirst,
  onPrev,
  onNext,
  onLast,
  nextMistake,
  onNextMistake,
  arrowsOn,
  onToggleArrows,
  plansOn,
  onTogglePlans,
  onFlip,
  hideNextMistake,
}: ControlsProps) {
  const noun = nextMistake?.kind === 'keyMoment' ? 'Next key moment' : 'Next mistake'
  return (
    <div className="flex h-16 min-w-0 items-center gap-2 pl-7" role="group" aria-label="Board controls">
      <button type="button" className="icon-btn" aria-label="Start of the game (overview)" disabled={atStart} onClick={onFirst}>
        <Icon name="first" />
      </button>
      <button type="button" className="icon-btn" aria-label="Previous move" disabled={atStart} onClick={onPrev}>
        <Icon name="prev" />
      </button>
      <button type="button" className="icon-btn" aria-label="Next move" disabled={atEnd} onClick={onNext}>
        <Icon name="next" />
      </button>
      <button type="button" className="icon-btn" aria-label="Last move" disabled={atEnd} onClick={onLast}>
        <Icon name="last" />
      </button>
      {!hideNextMistake && (
        <button
          type="button"
          className="btn btn-secondary btn-sm ml-2 min-w-0"
          onClick={nextMistake ? onNextMistake : onFirst}
        >
          <span className="truncate">{nextMistake ? `${noun} · ${nextMistake.ref}` : 'Back to overview'}</span>
        </button>
      )}
      <span className="min-w-2 flex-1" />
      <button type="button" className="icon-btn" aria-label="Engine arrows" aria-pressed={arrowsOn} onClick={onToggleArrows}>
        <Icon name="arrows" />
      </button>
      <button type="button" className="icon-btn" aria-label="Plan marks" aria-pressed={plansOn} onClick={onTogglePlans}>
        <Icon name="plans" />
      </button>
      <button type="button" className="icon-btn" aria-label="Flip board" onClick={onFlip}>
        <Icon name="flip" />
      </button>
    </div>
  )
}
