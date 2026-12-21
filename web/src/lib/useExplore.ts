// Explanations of the moves the reader tries on the board, fetched one at a time and kept for the page's life
// (in memory only: nothing is stored).

import { useEffect, useRef, useState } from 'react'

import type { MoveReport, Perspective } from '../types'
import { AnalyseError, analyse, isAbort } from './api'
import { onePlyPgn, stepRequest } from './explore'
import type { LinePreview } from './useReview'

export type ExploreState =
  | { status: 'loading'; ref: string }
  | { status: 'ready'; move: MoveReport }
  | { status: 'error'; ref: string; message: string }

/** Wait this long after the last move before asking, so stepping quickly through a line asks only once. */
const SETTLE_MS = 200

/** The explanation of the reader's move on the board, or null when the board doesn't show one (not their line, or
 * its start position). */
export function useExplore(preview: LinePreview | null, perspective: Perspective): ExploreState | null {
  const request = preview && preview.line.kind === 'explore' && preview.index >= 0 ? stepRequest(preview.line, preview.index) : null
  const key = request?.key ?? null
  const done = useRef(new Map<string, MoveReport>())
  const [result, setResult] = useState<{ key: string; state: ExploreState } | null>(null)

  useEffect(() => {
    if (!request || done.current.has(request.key)) return
    const { fenBefore, san, ply } = request
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      analyse(
        { pgn: onePlyPgn(fenBefore, san), perspective, explore: true },
        event => {
          if (event.type === 'move') {
            // The server numbers a one-move game's ply 1; the line's own numbering is what links resolve against.
            const move = { ...event.move, ply }
            done.current.set(request.key, move)
            setResult({ key: request.key, state: { status: 'ready', move } })
          } else if (event.type === 'error') {
            setResult({ key: request.key, state: { status: 'error', ref: request.ref, message: event.message } })
          }
        },
        controller.signal,
      ).catch(err => {
        if (isAbort(err)) return
        const message =
          err instanceof AnalyseError && err.kind === 'connection'
            ? 'Explaining moves you try needs the analysis server, and it could not be reached.'
            : err instanceof Error
              ? err.message
              : String(err)
        setResult({ key: request.key, state: { status: 'error', ref: request.ref, message } })
      })
    }, SETTLE_MS)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
    // `request` is rebuilt each render; `key` names it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, perspective])

  if (!request) return null
  const cached = done.current.get(request.key)
  if (cached) return { status: 'ready', move: cached }
  if (result?.key === request.key) return result.state
  return { status: 'loading', ref: request.ref }
}
