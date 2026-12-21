// The one polite live region (spec §11): a debounced feed of short
// sentences, plus the sentences themselves so they stay in one place.

import { useCallback, useEffect, useRef, useState } from 'react'

import type { MoveReport, MoveSkeleton } from '../types'
import { classLabel, refWithSymbol } from './format'
import { lineLabelText, lineNotation, type LineLabel, type ResolvedLine } from './moveLinks'

/** Quiet period before a message is spoken, so holding → reads only where it stops. */
export const ANNOUNCE_DELAY_MS = 250

export const ANNOUNCE_FINISHED = 'Analysis finished.'

/** Feed for `<LiveRegion>`: render `message` inside an `aria-live="polite" aria-atomic="true"` element.
 * `announce` replaces any message still waiting out the debounce. Saying the
 * same sentence twice in a row still announces it. */
export function useAnnouncer(delay: number = ANNOUNCE_DELAY_MS) {
  const [message, setMessage] = useState('')
  const timer = useRef<number | undefined>(undefined)
  const flip = useRef(false)

  const announce = useCallback(
    (text: string) => {
      window.clearTimeout(timer.current)
      timer.current = window.setTimeout(() => {
        // A trailing no-break space makes a repeated sentence a change, which is what re-announces it.
        flip.current = !flip.current
        setMessage(flip.current ? text : `${text} `)
      }, delay)
    },
    [delay],
  )

  const clear = useCallback(() => {
    window.clearTimeout(timer.current)
    setMessage('')
  }, [])

  useEffect(() => () => window.clearTimeout(timer.current), [])

  return { message, announce, clear }
}

// --- the sentences -----------------------------------------------------------

/** The reader moved to a ply: "19.Nxf6+??, Blunder: Takes the pawn, but the knight is lost to 19...Qxf6."
 * Not analysed yet: "24.Rxa8, not analysed yet." Ply 0: "Overview." */
export function announceMove(skeleton: MoveSkeleton[], moves: (MoveReport | undefined)[], ply: number): string {
  if (ply <= 0 || !skeleton[ply - 1]) return 'Overview.'
  const move = moves[ply - 1]
  if (!move) return `${skeleton[ply - 1].ref}, not analysed yet.`
  return `${refWithSymbol(move)}, ${classLabel(move)}: ${move.short}`
}

/** The overview opened over a move: "Overview, opened over 19.Nxf6+." */
export function announceOverview(skeleton: MoveSkeleton[], ply: number): string {
  return ply > 0 && skeleton[ply - 1] ? `Overview, opened over ${skeleton[ply - 1].ref}.` : 'Overview.'
}

/** A preview reached its target: "Punished by, after 19.Nxf6+: 19...Qxf6 20.Ng5 Qg7. Escape returns to the game."
 * A mating line adds "Checkmate." */
export function announcePreview(label: LineLabel, line: ResolvedLine, index: number): string {
  const shown = line.steps.slice(0, index + 1)
  const end = shown[shown.length - 1]?.end
  const moves = lineNotation(line.startPly, shown).join(' ')
  const ending = end === 'checkmate' ? ' Checkmate.' : end === 'stalemate' ? ' Stalemate.' : ''
  return `${lineLabelText(label)}: ${moves}. Escape returns to the game.${ending}`
}

/** One step of a preview: "21.Qxh7#, checkmate." */
export function announcePreviewStep(line: ResolvedLine, index: number): string {
  if (index < 0) return 'Start of the line.'
  const step = line.steps[index]
  if (!step) return ''
  const text = lineNotation(line.startPly, line.steps.slice(0, index + 1))[index]
  const end = step.end ? `, ${step.end}` : ''
  return `${text}${end}.`
}

/** The preview ended: "Back to the game at 20.Ng5." */
export function announceExit(skeleton: MoveSkeleton[], ply: number): string {
  return ply > 0 && skeleton[ply - 1] ? `Back to the game at ${skeleton[ply - 1].ref}.` : 'Back to the game at the start.'
}
