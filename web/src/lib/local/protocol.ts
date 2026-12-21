// Messages between the page and the Python worker (pythonWorker.ts).

/** The page asks the worker to run one /api/analyse request (its JSON body). */
export interface ToPython {
  request: string
  /** 8 bytes of header (state, answer length) and room for one search's answer. */
  sab: SharedArrayBuffer
  /** Absolute URL of the browser/ assets, ending in a slash. */
  base: string
  workers: number
  depth: number
  /** The page runs Maia-3 (maia3/), so Python may ask it for human moves. */
  maia: boolean
}

export type ToPage =
  /** Python waits (blocked) for these lines: answer through the SharedArrayBuffer. */
  | { type: 'search'; job: string }
  /** Python waits (blocked) for Maia-3's answer (chess_explainer/browser.py, hooks.maia). */
  | { type: 'maia'; job: string }
  /** A search Python will want soon. */
  | { type: 'prefetch'; job: string }
  /** One stream event, as JSON. */
  | { type: 'event'; event: string }
  /** The request is over: refused (no events were sent) with this message, or analysed (null). */
  | { type: 'done'; refused: string | null }
  /** Python could not be loaded, or raised. */
  | { type: 'failed'; message: string }

/** Answer states in the SharedArrayBuffer's first Int32. */
export const WAITING = 0
export const ANSWERED = 1
