import { useEffect, useRef, useState, type CSSProperties } from 'react'

import type { Key } from '@lichess-org/chessground/types'

import type { Classification, Side } from '../types'
import { Badge } from './Badge'

export interface MiniBoardProps {
  fen: string
  /** White at the bottom for a White move, Black for a Black move. */
  orientation?: Side
  /** Highlights both squares in the last-move yellow; the badge goes on the second one. */
  lastMove?: [Key, Key]
  /** Class of the move just played. Shown as a badge only while the board is at least 200px wide. */
  cls?: Classification | string
  /** Describes the position. Without it the board is decorative (`aria-hidden`). */
  label?: string
  className?: string
}

const ROLES: Record<string, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' }
const BADGE_MIN_WIDTH = 200

/** Markup for the last-move squares and the pieces of a FEN (file/rank 0-7 from the top-left of the shown board).
 * Chessground's `piece` is not an element React knows, so it is written as HTML: static, from known roles only. */
function boardHtml(fen: string, flip: boolean, lastMove: readonly Key[] | undefined): string {
  const place = (f: number, r: number) => `--f:${flip ? 7 - f : f};--r:${flip ? 7 - r : r}`
  let html = ''
  for (const sq of lastMove ?? []) {
    const { f, r } = squareAt(sq, flip)
    html += `<i class="lm" style="--f:${f};--r:${r}"></i>`
  }
  fen
    .split(' ')[0]
    .split('/')
    .forEach((row, r) => {
      let f = 0
      for (const ch of row) {
        if (ch >= '1' && ch <= '8') {
          f += Number(ch)
          continue
        }
        const role = ROLES[ch.toLowerCase()]
        if (role) html += `<piece class="${ch === ch.toUpperCase() ? 'white' : 'black'} ${role}" style="${place(f, r)}"></piece>`
        f++
      }
    })
  return html
}

/** Position of a square on the shown board. */
function squareAt(sq: Key, flip: boolean): { f: number; r: number } {
  const f = sq.charCodeAt(0) - 97
  const r = 8 - Number(sq[1])
  return flip ? { f: 7 - f, r: 7 - r } : { f, r }
}

/** A static board for cards: pieces drawn with chessground's own piece CSS, no chessground instance. */
export function MiniBoard({ fen, orientation = 'white', lastMove, cls, label, className }: MiniBoardProps) {
  const el = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const flip = orientation === 'black'

  useEffect(() => {
    const node = el.current
    if (!node) return
    const observer = new ResizeObserver(entries => setWidth(entries[0].contentRect.width))
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  const html = boardHtml(fen, flip, lastMove)
  const dest = lastMove ? squareAt(lastMove[1], flip) : undefined
  // The disc is 36% of a square (0.045 x the board); the white keyline around it is 3/36 of the disc.
  const size = Math.round(0.045 * width)
  const showBadge = !!cls && !!dest && width >= BADGE_MIN_WIDTH
  const a11y = label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': true }

  return (
    <div ref={el} className={['mini-board', 'cg-wrap', className].filter(Boolean).join(' ')} {...a11y}>
      <div className="contents" dangerouslySetInnerHTML={{ __html: html }} />
      {showBadge && dest && (
        <Badge
          cls={cls}
          style={
            {
              '--size': `${size}px`,
              '--b-ring': '0 0 0 calc(var(--size) * 0.083) var(--color-white)',
              left: `calc(${(dest.f + 0.83) * 12.5}% - var(--size) / 2)`,
              top: `calc(${(dest.r + 0.17) * 12.5}% - var(--size) / 2)`,
              zIndex: 3,
            } as CSSProperties
          }
        />
      )}
    </div>
  )
}
