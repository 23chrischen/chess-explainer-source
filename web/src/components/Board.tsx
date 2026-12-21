import { Chessground } from '@lichess-org/chessground'
import type { Api } from '@lichess-org/chessground/api'
import type { Config } from '@lichess-org/chessground/config'
import type { DrawBrushes, DrawShape } from '@lichess-org/chessground/draw'
import type { Dests, Key } from '@lichess-org/chessground/types'
import { useEffect, useRef, useSyncExternalStore, type CSSProperties } from 'react'

import { BRUSHES } from '../lib/boardTheme'
import type { Side } from '../types'

export interface BoardProps {
  fen: string
  orientation: Side
  turnColor: Side
  lastMove?: [Key, Key]
  check?: boolean
  /** Automatic shapes: arrows and class badges (see `boardShapes` in lib/boardTheme). */
  shapes?: DrawShape[]
  brushes?: Partial<DrawBrushes>
  /** When set, the side to move may play one of these moves; otherwise the board is view-only
   * (arrows can still be drawn with the right mouse button). */
  movable?: { dests: Dests; onMove: (orig: Key, dest: Key) => void }
  coordinates?: boolean
  /** A line preview: the last-move tint turns blue (`is-preview`). */
  preview?: boolean
  /** Turns piece animation off. Follows `prefers-reduced-motion` when left out. */
  reducedMotion?: boolean
  /** Board edge in px. Left out, the frame takes `--board` from its ancestors (the Review workspace sets it). */
  size?: number
  className?: string
  /** Accessible description of the position, e.g. "Position after 19.Nxf6+, Black to move." */
  label?: string
}

const REDUCED_MOTION = '(prefers-reduced-motion: reduce)'

function subscribeMotion(onChange: () => void) {
  const query = window.matchMedia(REDUCED_MOTION)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}
const prefersReducedMotion = () => window.matchMedia(REDUCED_MOTION).matches

/** React wrapper around Lichess's chessground board. The board is created once and updated in place, so pieces
 * animate from move to move. The wrapper is the framed square (`.board-frame`, index.css); chessground fills it. */
export function Board({
  fen,
  orientation,
  turnColor,
  lastMove,
  check = false,
  shapes = [],
  brushes,
  movable,
  coordinates = true,
  preview = false,
  reducedMotion,
  size,
  className,
  label = 'Chess board',
}: BoardProps) {
  const el = useRef<HTMLDivElement>(null)
  const api = useRef<Api | null>(null)
  const onMove = useRef(movable?.onMove)
  onMove.current = movable?.onMove
  const systemReducedMotion = useSyncExternalStore(subscribeMotion, prefersReducedMotion, () => false)
  const still = reducedMotion ?? systemReducedMotion

  const config: Config = {
    fen,
    orientation,
    turnColor,
    lastMove,
    check: check ? turnColor : false,
    coordinates,
    ranksPosition: 'left', // coordinates sit inside the board: ranks top-left of the a-file, files bottom-right of rank 1
    blockTouchScroll: false,
    viewOnly: false,
    movable: movable
      ? {
          free: false,
          color: turnColor,
          dests: movable.dests,
          showDests: true,
          events: { after: (orig, dest) => onMove.current?.(orig, dest) },
        }
      : { free: false, color: undefined, dests: new Map() },
    // Always on: chessground builds the ghost (the faded piece left on the start square) only when the board is
    // created draggable, and the board is often created view-only while a game is still being analysed.
    // Nothing can be picked up without `movable` anyway: its colour is unset then.
    draggable: { enabled: true, showGhost: true },
    selectable: { enabled: !!movable },
    premovable: { enabled: false },
    highlight: { lastMove: true, check: true },
    animation: { enabled: !still, duration: 240 },
    drawable: {
      enabled: true,
      visible: true,
      brushes: (brushes ?? BRUSHES) as DrawBrushes,
      autoShapes: shapes,
    },
  }

  useEffect(() => {
    if (!el.current) return
    api.current = Chessground(el.current, config)
    return () => {
      api.current?.destroy()
      api.current = null
    }
    // Created once; later changes go through api.set below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Push only what changed: setting a FEN also clears arrows the user drew,
  // which should survive re-renders that don't change the position.
  const prev = useRef<{ fen?: string; state?: string; shapes?: string; dests?: Dests }>({})
  useEffect(() => {
    const cg = api.current
    if (!cg) return
    const p = prev.current
    const state = JSON.stringify([orientation, turnColor, lastMove, check, !!movable, still, coordinates])
    // Re-renders that change nothing on the board (the page updates often) skip chessground's
    // configure-and-redraw, which would otherwise run mid-drag.
    if (fen !== p.fen || state !== p.state || movable?.dests !== p.dests) {
      const update: Config = { ...config }
      if (fen === p.fen) delete update.fen
      cg.set(update)
    }
    const shapesKey = JSON.stringify(shapes)
    if (shapesKey !== p.shapes) cg.setAutoShapes(shapes)
    prev.current = { fen, state, shapes: shapesKey, dests: movable?.dests }
  })

  return (
    <div
      className={['board-frame', preview && 'is-preview', className].filter(Boolean).join(' ')}
      style={size ? ({ '--board': `${size}px` } as CSSProperties) : undefined}
      role="img"
      aria-label={label}
    >
      <div ref={el} />
    </div>
  )
}
