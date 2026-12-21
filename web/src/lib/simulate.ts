// Replays a finished report as if it were being analysed live, so the
// streaming UI can be seen and tested without the Python server
// (open the app with ?simulate=opera, or ?simulate=user_game&failAt=24).

import type { GameReport, StreamEvent } from '../types'
import { AnalyseError } from './api'

export interface SimulateOptions {
  /** Average time between analysed moves. Default 450. */
  msPerMove?: number
  /** Wait in the queue first, as the server does when another analysis is running: `start`, then `queued`, then
   * the moves after a pause. */
  queued?: boolean
  /** The engine fails after this many moves: an `error` event, then the stream ends. */
  failAt?: number
  /** The connection drops after this many moves: the promise rejects with a `connection` AnalyseError. */
  dropAt?: number
}

export const DEFAULT_MS_PER_MOVE = 450
export const QUEUED_MS = 2500

export function simulateAnalysis(
  report: GameReport,
  onEvent: (event: StreamEvent) => void,
  signal: AbortSignal,
  options: SimulateOptions | number = {},
): Promise<void> {
  const { msPerMove = DEFAULT_MS_PER_MOVE, queued = false, failAt, dropAt } =
    typeof options === 'number' ? { msPerMove: options } : options
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException('Aborted', 'AbortError'))
      return
    }
    const timers: ReturnType<typeof setTimeout>[] = []
    const later = (ms: number, fn: () => void) => timers.push(setTimeout(fn, ms))
    signal.addEventListener(
      'abort',
      () => {
        timers.forEach(t => clearTimeout(t))
        reject(new DOMException('Aborted', 'AbortError'))
      },
      { once: true },
    )

    const total = report.moves.length
    const start = (): StreamEvent => ({
      type: 'start',
      headers: report.headers,
      total,
      engine: report.engine,
      settings: report.depth,
      moves: report.moves.map(m => ({
        ply: m.ply,
        move_number: m.move_number,
        color: m.color,
        san: m.san,
        uci: m.uci,
        ref: m.ref,
        fen_before: m.fen_before,
        fen_after: m.fen_after,
      })),
    })

    // Time at which each stage happens, counted from the moment the analysis starts.
    let wait = 0
    onEvent(start())
    if (queued) {
      onEvent({ type: 'queued' })
      wait = QUEUED_MS
    }

    // Only the moves before a failure or a dropped connection are delivered.
    const stop = Math.min(failAt ?? Infinity, dropAt ?? Infinity)
    const delivered = Math.max(0, Math.min(total, stop))
    report.moves.slice(0, delivered).forEach((move, i) => {
      // Uneven pacing, like real searches: sharp positions take longer.
      const jitter = ((i * 37) % 11) / 10
      later(wait + msPerMove * (i + 1) + msPerMove * jitter * 0.6, () => onEvent({ type: 'move', move }))
    })

    const endAt = wait + msPerMove * (delivered + 2)
    if (stop < total) {
      if (dropAt !== undefined && dropAt <= (failAt ?? Infinity)) {
        later(endAt, () => reject(new AnalyseError('The connection to the server was lost during the analysis.', 'connection')))
      } else {
        later(endAt, () => {
          onEvent({ type: 'error', message: 'The engine stopped responding (simulated failure).' })
          resolve()
        })
      }
      return
    }
    later(endAt, () => {
      onEvent({ type: 'report', report })
      resolve()
    })
  })
}

/** Reads `?simulate=<id>&ms=300&queued=1&failAt=24&dropAt=30` from a query string. */
export function parseSimulateParams(search: string): { id: string; options: SimulateOptions } | null {
  const params = new URLSearchParams(search)
  const id = params.get('simulate')
  if (!id || !/^[A-Za-z0-9_-]+$/.test(id)) return null
  const count = (name: string): number | undefined => {
    const value = params.get(name)
    return value !== null && /^\d+$/.test(value) ? Number(value) : undefined
  }
  const options: SimulateOptions = {}
  const ms = count('ms')
  if (ms !== undefined && ms > 0) options.msPerMove = ms
  const queued = params.get('queued')
  if (queued !== null && queued !== '0' && queued !== 'false') options.queued = true
  const failAt = count('failAt')
  if (failAt !== undefined) options.failAt = failAt
  const dropAt = count('dropAt')
  if (dropAt !== undefined) options.dropAt = dropAt
  return { id, options }
}
