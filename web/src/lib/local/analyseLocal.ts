// Analysis in the browser (VITE_ANALYSIS=browser): the same requests and events as the server's /api/analyse, but run
// here. The explainer's Python runs in a module worker (pythonWorker.ts) and Stockfish in a pool of workers
// (enginePool.ts); this page routes Python's searches to the pool and answers them through a SharedArrayBuffer.
// Maia-3, which predicts the moves people at each rating play, runs in a worker of its own (maia3/, AGPL-3).

import type { ServerStatus, StreamEvent } from '../../types'
import { AnalyseError, type AnalyseOptions } from '../api'
import { EnginePool, type EngineWorker } from './enginePool'
import { MaiaClient } from './maia3/client'
import type { MaiaQuery } from './maia3/protocol'
import { ANSWERED, type ToPage, type ToPython } from './protocol'

/** Depth 16 takes half the time of the server's 18 (a 90-move game in about 47 s on a 4-core laptop) and changed
 * about 5% of the error calls in measurements. Keep in step with chess_explainer/browser.py's DEFAULT_DEPTH. */
const DEPTH = 16
const MAX_TIME_S = 10 // EngineSettings.max_time
const HASH_MB = 128 // shared out between the engines
const ANSWER_BYTES = 1 << 20
/** Maia-3 ratings (chess_explainer/human.py MAIA3_GRID): the page then asks for the reader's rating. */
const MAIA3_GRID = Array.from({ length: 21 }, (_, i) => 600 + 100 * i)

/** Engines to run side by side: one per core, at most 4 (more ran no faster in measurements). */
function engineCount(): number {
  const cores = typeof navigator === 'undefined' ? 2 : navigator.hardwareConcurrency || 2
  return Math.max(1, Math.min(4, cores))
}

/** Where the build put browser/ (see browserAssets.ts), as an absolute URL for the workers. */
function assetBase(): string {
  return new URL('browser/', document.baseURI).href
}

/** What /api/status would answer. Analysis needs a cross-origin isolated page (for SharedArrayBuffer). */
export function localStatus(): ServerStatus {
  if (typeof SharedArrayBuffer === 'undefined' || !globalThis.crossOriginIsolated) {
    return {
      ok: false,
      error:
        'This page analyses games in your browser, which needs cross-origin isolation: serve it with the headers ' +
        'Cross-Origin-Opener-Policy: same-origin and Cross-Origin-Embedder-Policy: require-corp.',
    }
  }
  return {
    ok: true,
    engine: 'Stockfish 19 Lite (in your browser)',
    settings: `depth ${DEPTH} (max ${MAX_TIME_S}s per position)`,
    workers: engineCount(),
    human_levels: MAIA3_GRID,
    human_model: 'maia3',
  }
}

let pool: EnginePool | null = null
let python: Worker | null = null
let maia: MaiaClient | null = null // kept between analyses, like the engines
let turn: Promise<unknown> = Promise.resolve() // one analysis at a time, like the server

function stockfish(): EngineWorker {
  return new Worker(`${assetBase()}engine/stockfish-19-lite-single.js`) as unknown as EngineWorker
}

/** Stop everything under way: the next analysis starts fresh workers (finished searches are kept). */
function stop(): void {
  python?.terminate()
  python = null
  pool?.reset()
}

const abortError = () => new DOMException('The analysis was cancelled.', 'AbortError')

/** Like api.analyse(), run in this page. */
export function analyseLocal(
  options: AnalyseOptions,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const run = turn.then(() => runOne(options, onEvent, signal))
  turn = run.catch(() => {})
  return run
}

function runOne(options: AnalyseOptions, onEvent: (event: StreamEvent) => void, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) return Promise.reject(abortError())
  const status = localStatus()
  if (!status.ok) return Promise.reject(new AnalyseError(status.error ?? 'Analysis is not available.'))

  const workers = engineCount()
  pool ??= new EnginePool(stockfish, workers, HASH_MB)
  python ??= new Worker(new URL('./pythonWorker.ts', import.meta.url), { type: 'module' })
  maia ??= new MaiaClient(assetBase())
  const engines = pool
  const human = maia
  const worker = python
  const sab = new SharedArrayBuffer(8 + ANSWER_BYTES)
  const flag = new Int32Array(sab, 0, 2)
  const data = new Uint8Array(sab, 8)

  const answer = (text: string) => {
    let bytes = new TextEncoder().encode(text)
    if (bytes.length > ANSWER_BYTES) bytes = new TextEncoder().encode(JSON.stringify({ error: 'An engine answer was too long.' }))
    data.set(bytes)
    flag[1] = bytes.length
    Atomics.store(flag, 0, ANSWERED)
    Atomics.notify(flag, 0)
  }

  return new Promise<void>((resolve, reject) => {
    let finished = false // a report or an error event arrived
    const end = (err?: unknown) => {
      signal?.removeEventListener('abort', onAbort)
      worker.onmessage = null
      worker.onerror = null
      if (err) reject(err)
      else resolve()
    }
    const onAbort = () => {
      stop()
      end(abortError())
    }
    signal?.addEventListener('abort', onAbort)

    worker.onmessage = (event: MessageEvent<ToPage>) => {
      const message = event.data
      switch (message.type) {
        case 'search':
          engines.search(JSON.parse(message.job)).then(
            lines => answer(JSON.stringify(lines)),
            (err: unknown) => answer(JSON.stringify({ error: err instanceof Error ? err.message : String(err) })),
          )
          break
        case 'maia': {
          const job = JSON.parse(message.job) as MaiaQuery | { load: true }
          const reply = 'load' in job ? human.ready().then(() => ({ ready: true })) : human.query(job)
          reply.then(
            result => answer(JSON.stringify(result)),
            (err: unknown) => answer(JSON.stringify({ error: err instanceof Error ? err.message : String(err) })),
          )
          break
        }
        case 'prefetch':
          engines.prefetch(JSON.parse(message.job))
          break
        case 'event': {
          const parsed = JSON.parse(message.event) as StreamEvent
          if (parsed.type === 'report' || parsed.type === 'error') finished = true
          onEvent(parsed)
          break
        }
        case 'done':
          if (message.refused !== null) end(new AnalyseError(message.refused))
          else if (!finished) end(new AnalyseError('The analysis ended without a report.'))
          else end()
          break
        case 'failed':
          stop() // Python may be in a bad state: load it afresh next time
          end(new AnalyseError(`The analysis failed: ${message.message}`))
          break
      }
    }
    worker.onerror = event => {
      event.preventDefault()
      stop()
      end(new AnalyseError(`The analysis failed: ${event.message || 'the Python worker stopped.'}`))
    }
    const request: ToPython = {
      request: JSON.stringify({
        pgn: options.pgn,
        game: options.game ?? 1,
        perspective: options.perspective ?? null,
        ...(options.ratings ? { ratings: options.ratings } : {}),
        ...(options.explore ? { explore: true } : {}),
      }),
      sab,
      base: assetBase(),
      workers,
      depth: DEPTH,
      maia: true,
    }
    worker.postMessage(request)
  })
}
