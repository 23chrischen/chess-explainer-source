import { Icon } from '../Icon'

export type MobileBarMode = 'game' | 'overview' | 'preview'

export interface MobileBarMiddle {
  label: string
  /** `primary` is the ink button: the one primary of the viewport (Back to game, Start the review, Back to {ref}). */
  kind: 'primary' | 'secondary'
  onPress(): void
}

export interface MobileBarProps {
  /** What ◀ ▶ step: the game, or (in a preview) the line. */
  mode: MobileBarMode
  middle: MobileBarMiddle
  onPrev(): void
  onNext(): void
  prevDisabled: boolean
  nextDisabled: boolean
}

const STEP_LABELS: Record<MobileBarMode, { prev: string; next: string }> = {
  game: { prev: 'Previous move', next: 'Next move' },
  overview: { prev: 'Previous move', next: 'Next move' },
  preview: { prev: 'Previous move in the line', next: 'Next move in the line' },
}

/** The sticky bottom bar of the touch layouts (§7.15): ◀, one wide contextual button, ▶. 72px plus the safe area. */
export function MobileBar({ mode, middle, onPrev, onNext, prevDisabled, nextDisabled }: MobileBarProps) {
  const labels = STEP_LABELS[mode]
  return (
    <div
      className="sticky bottom-0 z-20 flex gap-2 bg-canvas px-4 pt-3 pb-[calc(12px+env(safe-area-inset-bottom))] shadow-[inset_0_1px_0_var(--color-hairline)]"
      role="group"
      aria-label="Move controls"
      data-mode={mode}
    >
      <button type="button" className="icon-btn lg" aria-label={labels.prev} disabled={prevDisabled} onClick={onPrev}>
        <Icon name="prev" />
      </button>
      <button
        type="button"
        className={`btn min-w-0 flex-1 px-3 ${middle.kind === 'primary' ? 'btn-primary' : 'btn-secondary'}`}
        onClick={middle.onPress}
        aria-keyshortcuts={mode === 'preview' ? 'Escape' : undefined}
      >
        <span className="truncate">{middle.label}</span>
      </button>
      <button type="button" className="icon-btn lg" aria-label={labels.next} disabled={nextDisabled} onClick={onNext}>
        <Icon name="next" />
      </button>
    </div>
  )
}
