import { useCallback, useEffect, useMemo, useRef } from 'react'

import type { LineStep } from '../../lib/chess'
import { lineLabelText, lineNotation, type LineLabel } from '../../lib/moveLinks'
import { centerInScroller, watchScrollEdges } from '../../lib/useScrollEdges'
import { Icon } from '../Icon'
import './PreviewStrip.css'

export interface PreviewStripProps {
  /** Where the line comes from: **Title** · lead **anchor** tail (`lineLabel()` in moveLinks). */
  label: LineLabel
  /** Ply of the line's first move, for numbering the chips. */
  startPly: number
  steps: LineStep[]
  /** The step shown: -1 is the position the line starts from ("Start"), up to steps.length - 1. */
  index: number
  /** Step the line by one: -1 or +1. */
  onStep(delta: number): void
  /** Show a step without animating (-1 = Start). */
  onJump(index: number): void
  /** Leave the preview and return to the game. */
  onBack(): void
  /** `controls`: the 64px slot of the desktop stage. `top`: above the top plate on touch layouts (Stage sets it). */
  placement?: 'controls' | 'top'
  /** The step shown is a move of the game: a quiet link opens the move-by-move review on it ("Explain 19.Nxf6+"). */
  openMove?: { label: string; onOpen(): void } | null
  /** Allow the step arrows. They also need a stage at least 560px wide, so at 1366x768 (532) they stay hidden. */
  showArrows?: boolean
}

/** Keeps the current chip clear of the scroll fades without ever scrolling the page. */
const FADE = 24

function keepInView(box: HTMLElement, chip: HTMLElement) {
  const b = box.getBoundingClientRect()
  const c = chip.getBoundingClientRect()
  const fadeLeft = box.scrollLeft > 1 ? FADE : 0
  const fadeRight = box.scrollLeft + box.clientWidth < box.scrollWidth - 1 ? FADE : 0
  if (c.left < b.left + fadeLeft || c.right > b.right - fadeRight) centerInScroller(box, chip, 'x')
}

function Label({ label }: { label: LineLabel }) {
  const { title, lead, anchor, tail } = label
  return (
    <span className="pstrip-label">
      <b>{title}</b>
      {(lead || anchor || tail) && (
        <>
          {' · '}
          {lead}
          {anchor && (
            <>
              {' '}
              <b>{anchor}</b>
            </>
          )}
          {tail && <> {tail}</>}
        </>
      )}
    </span>
  )
}

/** The line preview strip: where the line comes from, a chip per move, the step count, a Checkmate/Stalemate flag
 * and "Back to game", the one primary while a preview is open. */
export function PreviewStrip({
  label,
  startPly,
  steps,
  index,
  onStep,
  onJump,
  onBack,
  placement = 'controls',
  showArrows = true,
  openMove,
}: PreviewStripProps) {
  const touch = placement === 'top'
  const arrows = !touch && showArrows
  const notation = useMemo(() => lineNotation(startPly, steps), [startPly, steps])
  const end = steps[steps.length - 1]?.end
  const last = steps.length - 1
  const count = index < 0 ? `Start · 0 of ${steps.length}` : `${index + 1} of ${steps.length}`

  const scroller = useRef<HTMLDivElement | null>(null)
  const setScroller = useCallback((el: HTMLDivElement | null) => {
    scroller.current = el
    return el ? watchScrollEdges(el, 'x') : undefined
  }, [])

  // On the last step the Checkmate / Stalemate flag that follows its chip is kept in view too.
  useEffect(() => {
    const box = scroller.current
    if (!box) return
    const chip = box.querySelector<HTMLElement>('[aria-current="step"]')
    const flag = index === steps.length - 1 ? box.querySelector<HTMLElement>('.strip-flag') : null
    const target = flag ?? chip
    if (target) keepInView(box, target)
  }, [index, steps])

  return (
    <div className="pstrip on-color" data-placement={placement} role="group" aria-label={`Line preview: ${lineLabelText(label)}`}>
      <div className="pstrip-grid">
        <div className="pstrip-head">
          <Label label={label} />
          {openMove && (
            <button type="button" className="pstrip-open focus-gap" onClick={openMove.onOpen}>
              {`Explain ${openMove.label}`}
            </button>
          )}
          <span className="pstrip-count">{count}</span>
        </div>

        {arrows && (
          <div className="pstrip-arrows">
            <button type="button" className="icon-btn focus-gap" aria-label="Previous move in the line" disabled={index < 0} onClick={() => onStep(-1)}>
              <Icon name="prev" />
            </button>
            <button type="button" className="icon-btn focus-gap" aria-label="Next move in the line" disabled={index >= last} onClick={() => onStep(1)}>
              <Icon name="next" />
            </button>
          </div>
        )}

        <div ref={setScroller} className="pstrip-chips scroll-x" data-arrows={arrows ? 'on' : 'off'}>
          <button
            type="button"
            className="lchip focus-gap"
            data-start=""
            aria-current={index < 0 ? 'step' : undefined}
            onClick={() => onJump(-1)}
          >
            Start
          </button>
          {notation.map((text, i) => (
            <button
              key={i}
              type="button"
              className="lchip focus-gap"
              data-ahead={i > index ? '' : undefined}
              aria-current={i === index ? 'step' : undefined}
              onClick={() => onJump(i)}
            >
              {text}
            </button>
          ))}
          {end && (
            <span className="strip-flag" data-kind={end}>
              {end === 'checkmate' ? 'Checkmate' : 'Stalemate'}
            </span>
          )}
        </div>

        {!touch && (
          <button type="button" className="btn btn-primary pstrip-back focus-gap" aria-keyshortcuts="Escape" onClick={onBack}>
            <Icon name="back" />
            <span>Back to game</span>
            <kbd className="kbd pstrip-esc" aria-hidden="true">
              Esc
            </kbd>
          </button>
        )}
      </div>
    </div>
  )
}
