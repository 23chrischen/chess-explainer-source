// Navigation state for a game under review: which ply is shown, whether the
// overview is open, board orientation, engine arrows, and an optional line
// being previewed on the board (spec §5.3).

import type { Key } from '@lichess-org/chessground/types'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import type { MoveReport, MoveSkeleton, Perspective, Side } from '../types'
import { gameEnd, kingSquare, sanGivesCheck, turnOf, uciSquares } from './chess'
import { refAt, type ResolvedLine } from './moveLinks'
import { loadArrows, saveArrows } from './storage'
import { prefersReducedMotion } from './useLayout'

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

/** A preview shows the start position first, waits this long, then steps. */
export const FIRST_STEP_MS = 280
/** Time between the steps that follow. */
export const STEP_MS = 520

export interface LinePreview {
  line: ResolvedLine
  index: number // move of the line shown; -1 = the position the line starts from
  target: number // index the animation is heading to
}

/** Where a preview was started from, so leaving it can put the reader back. */
export interface PreviewOrigin {
  el?: HTMLElement | null
  scrollY?: number
}

export interface BoardView {
  fen: string
  lastMove?: [Key, Key]
  check: boolean
  turnColor: Side
  /** The shown position is checkmate or stalemate (only when it is the end of a game or a line). */
  end?: 'checkmate' | 'stalemate'
  /** The checkmated king, for the mate disc. */
  matedKing?: Key
}

export interface UseReviewOptions {
  initialPly?: number
  /** Orientation starts from the reader's side. */
  perspective?: Perspective
}

interface PreviewState extends LinePreview {
  /** Next step is the first after a click: wait FIRST_STEP_MS instead of STEP_MS. */
  lead: boolean
}

function clampPly(ply: number, total: number): number {
  return Math.max(0, Math.min(ply, total))
}

function startOrientation(perspective: Perspective | undefined): Side {
  return perspective === 'black' ? 'black' : 'white'
}

/** The board at a game ply (0 = the starting position). */
export function gameView(skeleton: MoveSkeleton[], ply: number): BoardView {
  const move = ply > 0 ? skeleton[ply - 1] : undefined
  if (!move) {
    const fen = skeleton[0]?.fen_before ?? START_FEN
    return { fen, check: false, turnColor: turnOf(fen) }
  }
  const turnColor = turnOf(move.fen_after)
  const mated = move.san.endsWith('#')
  const end = mated ? 'checkmate' : ply === skeleton.length ? gameEnd(move.fen_after) : undefined
  return {
    fen: move.fen_after,
    lastMove: uciSquares(move.uci),
    check: sanGivesCheck(move.san),
    turnColor,
    end,
    matedKing: end === 'checkmate' ? kingSquare(move.fen_after, turnColor) : undefined,
  }
}

/** The board during a preview: the line's start position (index -1, with the
 * game's last move when the line starts from the game) or one of its steps. */
export function previewView(skeleton: MoveSkeleton[], preview: LinePreview): BoardView {
  const { line, index } = preview
  if (index < 0) {
    const before = skeleton[line.startPly - 2]
    const prev =
      before && before.fen_after === line.startFen ? before : skeleton.find(m => m.fen_after === line.startFen)
    return {
      fen: line.startFen,
      lastMove: prev ? uciSquares(prev.uci) : undefined,
      check: prev ? sanGivesCheck(prev.san) : false,
      turnColor: turnOf(line.startFen),
    }
  }
  const step = line.steps[Math.min(index, line.steps.length - 1)]
  const turnColor = turnOf(step.fen)
  return {
    fen: step.fen,
    lastMove: step.lastMove,
    check: step.check,
    turnColor,
    end: step.end,
    matedKing: step.end === 'checkmate' ? kingSquare(step.fen, turnColor) : undefined,
  }
}

const SIDE_NAME: Record<Side, string> = { white: 'White', black: 'Black' }

/** The board's accessible name (§4.1): "Position after 19.Nxf6+, Black to move.",
 * "Line position after 21.Qxh7#. Black is checkmated.", "Starting position, White to move." */
export function boardLabel(skeleton: MoveSkeleton[], ply: number, view: BoardView, preview?: LinePreview | null): string {
  const toMove = SIDE_NAME[view.turnColor]
  let position: string
  let after: string | undefined
  if (preview) {
    position = 'Line position'
    if (preview.index < 0) return `Line start position, ${toMove} to move.`
    const step = preview.line.steps[Math.min(preview.index, preview.line.steps.length - 1)]
    after = refAt(preview.line.startPly + Math.min(preview.index, preview.line.steps.length - 1), step.san)
  } else {
    position = 'Position'
    const move = ply > 0 ? skeleton[ply - 1] : undefined
    if (!move) return `Starting position, ${toMove} to move.`
    after = move.ref
  }
  if (view.end === 'checkmate') return `${position} after ${after}. ${toMove} is checkmated.`
  if (view.end === 'stalemate') return `${position} after ${after}. ${toMove} is stalemated.`
  return `${position} after ${after}, ${toMove} to move.`
}

export function useReview(skeleton: MoveSkeleton[], options: UseReviewOptions = {}) {
  const total = skeleton.length
  const [ply, setPly] = useState(() => clampPly(options.initialPly ?? 0, total))
  const [overviewOpen, setOverviewOpen] = useState(false)
  const [orientation, setOrientation] = useState<Side>(() => startOrientation(options.perspective))
  const [preview, setPreview] = useState<PreviewState | null>(null)
  const [arrowsOn, setArrowsOn] = useState(loadArrows)
  const origin = useRef<PreviewOrigin | null>(null)

  // A different game (a new analysis, another report) starts over. Two empty
  // skeletons are the same "no game yet", so a fresh `[]` each render is harmless.
  const [seen, setSeen] = useState(skeleton)
  if (seen !== skeleton && (seen.length > 0 || skeleton.length > 0)) {
    setSeen(skeleton)
    setPly(0)
    setOverviewOpen(false)
    setPreview(null)
    setOrientation(startOrientation(options.perspective))
  }
  useEffect(() => {
    origin.current = null
  }, [skeleton])

  // Step a preview forward on a timer: the start position, a pause, then a move at a time.
  useEffect(() => {
    if (!preview || preview.index >= preview.target) return
    const timer = window.setTimeout(
      () => setPreview(p => (p && p.index < p.target ? { ...p, index: p.index + 1, lead: false } : p)),
      preview.lead ? FIRST_STEP_MS : STEP_MS,
    )
    return () => window.clearTimeout(timer)
  }, [preview])

  const goTo = useCallback(
    (next: number) => {
      origin.current = null
      setPreview(null)
      setOverviewOpen(false)
      setPly(clampPly(next, total))
    },
    [total],
  )

  const toggleOverview = useCallback(() => {
    origin.current = null
    setPreview(null)
    // Ply 0 is always the overview; there is nothing to toggle.
    if (ply > 0) setOverviewOpen(open => !open)
  }, [ply])

  /** Go to `next` with the overview open over it or not (Back and Forward put the reader back there). */
  const goToPosition = useCallback(
    (next: number, overview: boolean) => {
      origin.current = null
      setPreview(null)
      const at = clampPly(next, total)
      setPly(at)
      setOverviewOpen(overview && at > 0)
    },
    [total],
  )

  /** Show `line` on the board up to move `upTo`. A new line starts at its start
   * position and animates (jumping straight there under reduced motion). A
   * later move of the line already shown continues from where it is; an
   * earlier one steps back at once. */
  const playLine = useCallback((line: ResolvedLine, upTo: number, from?: PreviewOrigin) => {
    if (from) origin.current = from
    const target = Math.max(0, Math.min(upTo, line.steps.length - 1))
    const instant = prefersReducedMotion()
    setPreview(p => {
      if (p && p.line.startFen === line.startFen && sameMoves(p.line, line)) {
        if (instant || target <= p.index) return { line, index: target, target, lead: false }
        return { line, index: p.index, target, lead: true }
      }
      if (instant) return { line, index: target, target, lead: false }
      return { line, index: -1, target, lead: true }
    })
  }, [])

  /** Show `line` at step `index` at once, keeping where the preview was started from (a move played on the board). */
  const showLine = useCallback((line: ResolvedLine, index: number) => {
    setPreview({ line, index, target: index, lead: false })
  }, [])

  /** Jump to a step of the preview (-1 = its start position), without animating. */
  const previewTo = useCallback((index: number) => {
    setPreview(p => {
      if (!p) return p
      const next = Math.max(-1, Math.min(p.line.steps.length - 1, index))
      return p.index === next && p.target === next ? p : { ...p, index: next, target: next, lead: false }
    })
  }, [])

  const stepPreview = useCallback((delta: number) => {
    setPreview(p => {
      if (!p) return p
      const next = Math.max(-1, Math.min(p.line.steps.length - 1, p.index + delta))
      return p.index === next && p.target === next ? p : { ...p, index: next, target: next, lead: false }
    })
  }, [])

  const previewEdge = useCallback((edge: 'start' | 'end') => {
    setPreview(p => {
      if (!p) return p
      const next = edge === 'start' ? -1 : p.line.steps.length - 1
      return p.index === next && p.target === next ? p : { ...p, index: next, target: next, lead: false }
    })
  }, [])

  /** Leave the preview and return where it was started from (for restoring
   * focus and scroll); null when there was nothing to leave. */
  const exitPreview = useCallback((): PreviewOrigin | null => {
    const from = origin.current
    origin.current = null
    setPreview(null)
    return from
  }, [])

  const toggleArrows = useCallback(() => {
    const next = !arrowsOn
    setArrowsOn(next)
    saveArrows(next)
  }, [arrowsOn])

  const flip = useCallback(() => setOrientation(o => (o === 'white' ? 'black' : 'white')), [])

  const view = useMemo<BoardView>(
    () => (preview ? previewView(skeleton, preview) : gameView(skeleton, ply)),
    [preview, ply, skeleton],
  )

  return {
    ply,
    total,
    orientation,
    preview: preview as LinePreview | null,
    view,
    /** The overview replaces the explanation card: always at ply 0, or when opened over a move. */
    overview: ply === 0 || overviewOpen,
    arrowsOn,
    goTo,
    goToPosition,
    /** The overview is open over a move (not the overview of ply 0). */
    overviewOpen: ply > 0 && overviewOpen,
    next: () => goTo(ply + 1),
    prev: () => goTo(ply - 1),
    first: () => goTo(0),
    last: () => goTo(total),
    flip,
    setOrientation,
    toggleOverview,
    toggleArrows,
    playLine,
    showLine,
    previewTo,
    previewEdge,
    stepPreview,
    exitPreview,
  }
}

function sameMoves(a: ResolvedLine, b: ResolvedLine): boolean {
  return a.steps.length === b.steps.length && a.steps.every((s, i) => s.uci === b.steps[i].uci)
}

/** The analysed move shown at `ply`, if any (ply 0 is the start position). */
export function moveAt(moves: (MoveReport | undefined)[], ply: number): MoveReport | undefined {
  return ply > 0 ? moves[ply - 1] : undefined
}
