// Shared by the move list, the move strip and the key-moment rail: the game as numbered rows, the roving Tab
// stop, and keeping the current item in view by setting scrollTop / scrollLeft (never scrollIntoView, which would
// scroll the page too).

import { useCallback, useEffect, useRef, type RefObject } from 'react'

import { centerInScroller, watchScrollEdges } from '../../lib/useScrollEdges'
import type { MoveReport, MoveSkeleton } from '../../types'

/** Props shared by the vertical list (wide, tablet) and the horizontal strip (desktop, mobile). */
export interface MoveNavProps {
  skeleton: MoveSkeleton[]
  /** Analysed moves by index; undefined where Stockfish has not reached yet. */
  moves: (MoveReport | undefined)[]
  /** The game ply shown (0 = the start position). */
  ply: number
  /** The game move a line preview was started from: it gets the outlined "anchor" look instead of the ink fill. */
  anchorPly: number | null
  /** Plies of the key moments: their row number is ink. */
  keyPlies: Set<number>
  /** How many moves are analysed. Pending cells are read from `moves` (undefined), so this only has to agree with it. */
  frontier: number
  /** The ply Stockfish is working on: it shows a spinner. */
  analysingPly: number | null
  onSelect: (ply: number) => void
  className?: string
}

export interface MoveRow {
  number: number
  white?: MoveSkeleton
  black?: MoveSkeleton
}

/** The game as numbered rows of White's and Black's move. A game that starts from a position with Black to move
 * has an empty first White cell. */
export function moveRows(skeleton: MoveSkeleton[]): MoveRow[] {
  const rows: MoveRow[] = []
  for (const move of skeleton) {
    let row = rows[rows.length - 1]
    if (!row || row.number !== move.move_number) {
      row = { number: move.move_number }
      rows.push(row)
    }
    row[move.color] = move
  }
  return rows
}

/** The ply that is a Tab stop: the current move (the first one at the start position). */
export function tabStop(ply: number): number {
  return Math.max(1, ply)
}

const FADE = 24 // matches the scroll-area fade, so a row is never left where it is faded out

/** Keep `item` clear of the fades at both ends of `container`: a row that left the visible band ends up centred. */
export function keepInView(container: HTMLElement, item: HTMLElement): void {
  const box = container.getBoundingClientRect()
  const rect = item.getBoundingClientRect()
  const top = rect.top - box.top - container.clientTop
  if (top >= FADE && top + rect.height <= container.clientHeight - FADE) return
  container.scrollTop = Math.max(0, top + container.scrollTop - (container.clientHeight - rect.height) / 2)
}

/** Back to the start of a scroll area. */
export function scrollToStart(container: HTMLElement, axis: 'x' | 'y'): void {
  if (axis === 'y') container.scrollTop = 0
  else container.scrollLeft = 0
}

/** The element of a move, by its ply. */
export function cellAt(container: HTMLElement, ply: number): HTMLElement | null {
  return container.querySelector<HTMLElement>(`[data-ply="${ply}"]`)
}

/** The list follows the current move: scrolled to the middle once it leaves the visible band. */
export function followInList(list: HTMLElement, ply: number): void {
  const cell = ply > 0 ? cellAt(list, ply) : null
  if (cell) keepInView(list, cell)
  else if (ply === 0) scrollToStart(list, 'y')
}

/** The strip keeps the current move centred. */
export function followInStrip(strip: HTMLElement, ply: number): void {
  const cell = ply > 0 ? cellAt(strip, ply) : null
  if (cell) centerInScroller(strip, cell, 'x')
  else if (ply === 0) scrollToStart(strip, 'x')
}

/** Run `follow` when the ply changes, and again when the scroll area or its content changes size (the font
 * arriving, moves being analysed, a window resize), so the current move stays where it belongs. */
export function useFollow(box: RefObject<HTMLDivElement | null>, ply: number, follow: (el: HTMLElement, ply: number) => void) {
  useEffect(() => {
    const el = box.current
    if (!el) return undefined
    const run = () => follow(el, ply)
    run()
    const observer = new ResizeObserver(run)
    observer.observe(el)
    if (el.firstElementChild) observer.observe(el.firstElementChild)
    return () => observer.disconnect()
  }, [box, ply, follow])
}

/** A ref callback that fades the edges of a scroll area while also keeping the element for scrolling. */
export function useScrollBox(axis: 'x' | 'y') {
  const box = useRef<HTMLDivElement | null>(null)
  const ref = useCallback(
    (el: HTMLDivElement | null) => {
      box.current = el
      if (!el) return undefined
      const stop = watchScrollEdges(el, axis)
      return () => {
        box.current = null
        stop()
      }
    },
    [axis],
  )
  return [box, ref] as const
}

/** What a move cell needs to know about the move it shows. */
export function cellState(nav: MoveNavProps, move: MoveSkeleton) {
  const anchor = nav.anchorPly === move.ply
  return {
    move,
    report: nav.moves[move.ply - 1],
    current: !anchor && nav.ply === move.ply,
    anchor,
    analysing: nav.analysingPly === move.ply,
    tabbable: tabStop(nav.ply) === move.ply,
    onSelect: nav.onSelect,
  }
}
