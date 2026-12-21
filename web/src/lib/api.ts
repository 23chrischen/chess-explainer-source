import type { Perspective, ServerStatus, StreamEvent } from '../types'
import type { Pool } from './ratings'

/** Where games are analysed, fixed at build time (VITE_ANALYSIS): by `chess-explainer serve`'s API, or in this page
 * (Python in Pyodide and Stockfish as WebAssembly, see lib/local/). */
export const ANALYSIS: 'server' | 'browser' = import.meta.env.VITE_ANALYSIS === 'browser' ? 'browser' : 'server'

/** Ask the local server what it can do. Resolves to null when there is no
 * server (the app is hosted statically), so analysis is unavailable. */
export async function fetchStatus(signal?: AbortSignal): Promise<ServerStatus | null> {
  if (ANALYSIS === 'browser') return (await import('./local/analyseLocal')).localStatus()
  try {
    const res = await fetch('api/status', { signal, headers: { Accept: 'application/json' } })
    if (!res.ok) return null
    const type = res.headers.get('Content-Type') ?? ''
    if (!type.includes('json')) return null // e.g. a static host's index.html fallback
    return (await res.json()) as ServerStatus
  } catch {
    return null
  }
}

export interface AnalyseOptions {
  pgn: string
  game?: number // 1-based
  perspective?: Perspective
  /** Each side's rating, to tune the explanations to that level; otherwise the PGN's. */
  ratings?: { white?: { rating: number; pool: Pool }; black?: { rating: number; pool: Pool } }
  /** One move the reader tried on the board (a PGN with a FEN header and one move): a lighter, separate job. */
  explore?: boolean
}

/** `server`: the server said no (bad PGN, engine trouble). `connection`: it could not be reached or the stream was lost. */
export class AnalyseError extends Error {
  readonly kind: 'server' | 'connection'
  constructor(message: string, kind: 'server' | 'connection' = 'server') {
    super(message)
    this.kind = kind
  }
}

const LOST = 'The connection to the server was lost during the analysis.'

/** Start an analysis and call `onEvent` for each streamed event, in order.
 * Resolves when the stream ends; rejects with AnalyseError for problems the
 * user should read (bad PGN, server errors) and with an AbortError when
 * `signal` is aborted (which also stops the analysis on the server). */
export async function analyse(
  options: AnalyseOptions,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  if (ANALYSIS === 'browser') return (await import('./local/analyseLocal')).analyseLocal(options, onEvent, signal)
  let res: Response
  try {
    res = await fetch('api/analyse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/x-ndjson' },
      body: JSON.stringify({
        pgn: options.pgn,
        game: options.game ?? 1,
        perspective: options.perspective ?? null,
        ...(options.ratings ? { ratings: options.ratings } : {}),
        ...(options.explore ? { explore: true } : {}),
      }),
      signal,
    })
  } catch (err) {
    if (isAbort(err)) throw err
    throw new AnalyseError('Could not reach the local server. Is `chess-explainer serve` still running?', 'connection')
  }
  if (!res.ok || !res.body) {
    let message = `The server answered ${res.status}.`
    try {
      const data = await res.json()
      if (data && typeof data.error === 'string') message = data.error
    } catch {
      // keep the generic message
    }
    throw new AnalyseError(message)
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let finished = false // the server always ends a stream with a report or an error
  const flush = (final: boolean) => {
    let newline = buffer.indexOf('\n')
    while (newline >= 0) {
      emit(buffer.slice(0, newline))
      buffer = buffer.slice(newline + 1)
      newline = buffer.indexOf('\n')
    }
    if (final && buffer.trim()) {
      emit(buffer)
      buffer = ''
    }
  }
  const emit = (line: string) => {
    if (!line.trim()) return
    let event: StreamEvent
    try {
      event = JSON.parse(line) as StreamEvent
    } catch {
      throw new AnalyseError('The server sent something unexpected.')
    }
    if (event.type === 'report' || event.type === 'error') finished = true
    onEvent(event)
  }

  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      flush(false)
    }
    buffer += decoder.decode()
    flush(true)
  } catch (err) {
    if (isAbort(err) || err instanceof AnalyseError) throw err
    throw new AnalyseError(LOST, 'connection')
  }
  // The stream closed cleanly but before the end: the server went away mid-analysis.
  if (!finished) throw new AnalyseError(LOST, 'connection')
}

export function isAbort(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError'
}
