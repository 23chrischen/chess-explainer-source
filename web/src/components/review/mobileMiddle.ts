// The middle button of the MobileBar for each situation of the spec's §7.15 table.

import type { NextAction } from '../../lib/navigation'
import type { MobileBarMode } from './MobileBar'

/** What the middle button does: the integrator maps each action to its handler. */
export type MobileMiddleAction = 'back-to-game' | 'start-review' | 'back-to-move' | 'next-mistake' | 'next-key-moment' | 'overview'

export interface MobileMiddleInput {
  mode: MobileBarMode
  /** What "Start the review" opens, for ply 0: its label is the move, e.g. "10...f6?". */
  startTarget: { label: string } | null
  /** Set when the overview was opened over a move, e.g. "19.Nxf6+??". Unset at ply 0. */
  returnTo: { label: string } | null
  /** `nextAction()` from lib/navigation: the next mistake, else the next key moment of a game without errors, else
   * the overview. It sees analysed moves only, so the label is the same while a game is still being analysed. */
  next: NextAction
}

/** The middle button for each situation of the §7.15 table. `label` is the full text of the button. */
export function mobileMiddle({ mode, startTarget, returnTo, next }: MobileMiddleInput): {
  label: string
  kind: 'primary' | 'secondary'
  action: MobileMiddleAction
} {
  if (mode === 'preview') return { label: 'Back to game', kind: 'primary', action: 'back-to-game' }
  if (mode === 'overview') {
    if (returnTo) return { label: `Back to ${returnTo.label}`, kind: 'primary', action: 'back-to-move' }
    return { label: startTarget ? `Start the review · ${startTarget.label}` : 'Start the review', kind: 'primary', action: 'start-review' }
  }
  // The label names the move by its plain reference ("21.Nxf7"); `next.label` carries the engine symbol as well.
  if (next.kind === 'mistake') return { label: `Next mistake · ${next.target.ref}`, kind: 'secondary', action: 'next-mistake' }
  if (next.kind === 'keyMoment') return { label: `Next key moment · ${next.target.ref}`, kind: 'secondary', action: 'next-key-moment' }
  return { label: next.label, kind: 'secondary', action: 'overview' }
}
