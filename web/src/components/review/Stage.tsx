import type { DrawShape } from '@lichess-org/chessground/draw'
import type { ReactNode } from 'react'

import type { LayoutMode } from '../../lib/useLayout'
import type { BoardView, LinePreview } from '../../lib/useReview'
import type { Side } from '../../types'
import { Board, type BoardProps } from '../Board'
import { Controls, type ControlsProps } from './Controls'
import { EvalBar, type StageEval } from './EvalBar'
import { PlayerPlate, type PlayerPlateProps } from './PlayerPlate'
import { PreviewStrip, type PreviewStripProps } from './PreviewStrip'
import './Stage.css'

export type { StageEval } from './EvalBar'

export interface StageProps {
  view: BoardView
  orientation: Side
  /** Arrows, class badges and the mate disc (`boardShapes` in lib/boardTheme). */
  shapes: DrawShape[]
  /** The line being previewed; the stage turns cream. */
  preview: LinePreview | null
  /** The plate over the board and the one under it: `top` is the side at the top (it flips with the board). */
  plates: { top: PlayerPlateProps; bottom: PlayerPlateProps }
  /** The eval bar (`evalBarData` in lib/format), plus the exact figure for its accessible name. */
  eval: StageEval
  /** The controls row (desktop only; touch layouts use the MobileBar). */
  controls: ControlsProps
  /** The line preview strip. It takes the controls slot on desktop and sits above the top plate on touch layouts
   * (Stage sets its placement). */
  strip: PreviewStripProps | null
  mode: LayoutMode
  /** The board's accessible name (`boardLabel` in lib/useReview). */
  boardLabel?: string
  /** Lets the side to move play a move on the board (trying a move starts a side line). */
  movable?: BoardProps['movable']
  /** Replaces the built-in `Board`, for pages that place their own. */
  children?: ReactNode
}

/** Plates, eval bar, board and controls, as one block. At rest it has no fill; while a line is previewed it turns
 * cream (a spread, so nothing moves) and the preview strip takes over the controls row. */
export function Stage({
  view,
  orientation,
  shapes,
  preview,
  plates,
  eval: evalBar,
  controls,
  strip,
  mode,
  boardLabel,
  movable,
  children,
}: StageProps) {
  const touch = mode === 'tablet' || mode === 'mobile'
  const mobile = mode === 'mobile'
  const previewing = !!(preview ?? strip)

  return (
    <div id="stage" className="stage" data-mode={mode} data-preview={previewing ? '' : undefined}>
      {touch && strip && <PreviewStrip {...strip} placement="top" />}
      <div className="stage-grid">
        <PlayerPlate {...plates.top} mobile={mobile} />
        <div className="stage-board">
          <EvalBar
            whitePercent={evalBar.whitePercent}
            label={evalBar.label}
            leader={evalBar.leader}
            evalText={evalBar.evalText}
            flipped={orientation === 'black'}
            orientation={mobile ? 'horizontal' : 'vertical'}
          />
          {children ?? (
            <Board
              fen={view.fen}
              orientation={orientation}
              turnColor={view.turnColor}
              lastMove={view.lastMove}
              check={view.check}
              shapes={shapes}
              preview={!!preview}
              movable={movable}
              label={boardLabel}
            />
          )}
        </div>
        <PlayerPlate {...plates.bottom} mobile={mobile} />
        {!touch && (strip ? <PreviewStrip {...strip} placement="controls" /> : <Controls {...controls} />)}
      </div>
    </div>
  )
}
