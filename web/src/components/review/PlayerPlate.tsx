import { useLayoutEffect, useRef } from 'react'

import { formatAccuracy } from '../../lib/format'
import type { Side } from '../../types'
import './PlayerPlate.css'

export interface PlayerPlateProps {
  side: Side
  name: string
  accuracy: number | null
  /** This side is to move in the position shown: draws the ink dot. */
  toMove: boolean
  /** This side is checkmated in the position shown: "checkmated" replaces the dot. */
  mated: boolean
  /** Roles of the pieces this side has captured, most valuable first: 'q' | 'r' | 'b' | 'n' | 'p' (or the
   * full names). `sideMaterial(fen, side).captured` gives them. */
  captured: string[]
  /** Pawns ahead in material; above 0 only for the side that leads. */
  materialLead: number
  /** The move is not analysed yet: the accuracy reads "—". */
  pending: boolean
  /** Phone layout: 40px tall with 16px side padding (the stage plates are 32px and line up with the board). */
  mobile?: boolean
}

const ROLE_NAMES: Record<string, string> = {
  p: 'pawn',
  n: 'knight',
  b: 'bishop',
  r: 'rook',
  q: 'queen',
  pawn: 'pawn',
  knight: 'knight',
  bishop: 'bishop',
  rook: 'rook',
  queen: 'queen',
}

const SIDE_NAME: Record<Side, string> = { white: 'White', black: 'Black' }

/** "2 pawns, 1 knight" for a screen reader. */
function capturedText(roles: string[]): string {
  const counts = new Map<string, number>()
  for (const role of roles) counts.set(role, (counts.get(role) ?? 0) + 1)
  return Array.from(counts, ([role, n]) => `${n} ${role}${n === 1 ? '' : 's'}`).join(', ')
}

/** Chessground's `piece` is not an element React knows, so it is written as HTML (static, known roles only).
 * `same` overlaps the piece before it (one type), `type` starts a new type with a small gap. */
function piecesHtml(roles: string[], color: Side): string {
  return roles
    .map((role, i) => `<piece class="${color} ${role}${i === 0 ? '' : role === roles[i - 1] ? ' same' : ' type'}"></piece>`)
    .join('')
}

/** A plate that is too narrow for everything gives up room in steps: `tight` draws smaller, closer pieces, `lean`
 * leaves the pieces out and keeps the material lead. The name, accuracy and state never move. */
const FIT_LEVELS = ['full', 'tight', 'lean'] as const

function clipped(el: Element | null): boolean {
  return !!el && el.scrollWidth > el.clientWidth + 1
}

/** The name is cut short by a lack of room, as opposed to its own 40% limit (a long name is always cut there). */
function nameSqueezed(plate: HTMLElement): boolean {
  const name = plate.querySelector('.plate-name')
  if (!name || !clipped(name)) return false
  const style = getComputedStyle(plate)
  const room = plate.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
  return name.clientWidth < 0.4 * room - 1
}

/** One player's row: colour swatch, name, accuracy, who is to move (or "checkmated"), and what they have captured. */
export function PlayerPlate({ side, name, accuracy, toMove, mated, captured, materialLead, pending, mobile }: PlayerPlateProps) {
  const roles = captured.map(role => ROLE_NAMES[role]).filter((role): role is string => !!role)
  // Captured pieces are the other side's colour.
  const pieceColor: Side = side === 'white' ? 'black' : 'white'

  // `data-fit` is set on the element directly (React never renders it), by measuring whether the name or the
  // captured pieces got squeezed.
  const root = useRef<HTMLDivElement>(null)
  const content = `${mobile}|${captured.join('')}|${mated}|${toMove}|${materialLead}|${name}|${accuracy}|${pending}`
  useLayoutEffect(() => {
    const el = root.current
    if (!el) return
    const fit = () => {
      for (const level of FIT_LEVELS) {
        el.dataset.fit = level
        if (!nameSqueezed(el) && !clipped(el.querySelector('.plate-pieces'))) return
      }
    }
    fit()
    const observer = new ResizeObserver(fit)
    observer.observe(el)
    el.querySelectorAll(':scope > *').forEach(child => observer.observe(child))
    return () => observer.disconnect()
  }, [content])

  return (
    <div ref={root} className="plate" data-side={side} data-mobile={mobile ? '' : undefined} role="group" aria-label={`${SIDE_NAME[side]} player`}>
      <span className="plate-swatch" data-side={side} aria-hidden="true" />
      <span className="plate-name">{name}</span>
      <span className="plate-accuracy">
        Accuracy <b>{pending ? '—' : formatAccuracy(accuracy)}</b>
      </span>
      {mated ? (
        <span className="plate-mated">checkmated</span>
      ) : (
        toMove && (
          <span className="plate-dot">
            <span className="sr-only">to move</span>
          </span>
        )
      )}
      <span className="plate-spacer" />
      {roles.length > 0 && (
        <span
          className="cg-wrap plate-pieces"
          role="img"
          aria-label={`Captured: ${capturedText(roles)}`}
          dangerouslySetInnerHTML={{ __html: piecesHtml(roles, pieceColor) }}
        />
      )}
      {materialLead > 0 && (
        <span className="plate-lead">
          +{materialLead}
          <span className="sr-only"> material</span>
        </span>
      )}
    </div>
  )
}
