// Stockfish workers for analysis in the browser: a pool of single-threaded engines fed by a queue, the page-side half
// of chess_explainer/browser.py's BrowserEngine. Several one-thread engines each searching their own position are far
// faster than one engine with several threads (and need no cross-origin isolation of their own).

/** One search, as BrowserEngine asks for it (see chess_explainer/browser.py). */
export interface EngineJob {
  key: string
  fen: string
  moves: string[]
  multipv: number
  go: string
  urgent: boolean
  /** Search from an empty hash table (`ucinewgame` first), so the answer is the same every run. */
  fresh?: boolean
}

/** One line of a search's answer: scores from the side to move's point of view, as UCI gives them. */
export interface EngineLine {
  pv: string[]
  depth: number
  cp?: number
  mate?: number
}

/** What the pool needs of a worker (a Web Worker running Stockfish, or a fake in tests). */
export interface EngineWorker {
  postMessage(command: string): void
  terminate(): void
  onmessage: ((event: { data: unknown }) => void) | null
  onerror: ((event: unknown) => void) | null
}

const INFO = /^info .*?\bdepth (\d+)\b.*?\bmultipv (\d+)\b.*?\bscore (cp|mate) (-?\d+)\b.*?\bpv (.+)$/

/** A UCI `info` line with a principal variation, or null. Bound scores count too, as python-chess counts them. */
export function parseInfo(line: string): { multipv: number; line: EngineLine } | null {
  const m = INFO.exec(line.trim())
  if (!m) return null
  const [, depth, multipv, kind, value, pv] = m
  return {
    multipv: Number(multipv),
    line: { pv: pv.trim().split(/\s+/), depth: Number(depth), [kind]: Number(value) },
  }
}

interface Waiting {
  job: EngineJob
  resolve: (lines: EngineLine[]) => void
  reject: (err: Error) => void
}

class Slot {
  private listeners: ((line: string) => void)[] = []
  busy = true // until it has answered `readyok`
  readonly worker: EngineWorker

  constructor(worker: EngineWorker, hashMb: number, onReady: () => void, onDeath: (err: Error) => void) {
    this.worker = worker
    worker.onmessage = event => {
      const line = String(event.data)
      for (const listen of [...this.listeners]) listen(line)
    }
    worker.onerror = () => {
      onDeath(new Error('The chess engine stopped unexpectedly.'))
    }
    void (async () => {
      await this.send('uci', line => line === 'uciok')
      worker.postMessage(`setoption name Hash value ${hashMb}`)
      await this.send('isready', line => line === 'readyok')
      this.busy = false
      onReady()
    })()
  }

  /** Send `command`; resolves with every line up to and including the one `done` accepts. */
  send(command: string, done: (line: string) => boolean): Promise<string[]> {
    return new Promise(resolve => {
      const seen: string[] = []
      const listen = (line: string) => {
        seen.push(line)
        if (!done(line)) return
        this.listeners.splice(this.listeners.indexOf(listen), 1)
        resolve(seen)
      }
      this.listeners.push(listen)
      this.worker.postMessage(command)
    })
  }

  async search(job: EngineJob): Promise<EngineLine[]> {
    if (job.fresh) this.worker.postMessage('ucinewgame')
    this.worker.postMessage(`setoption name MultiPV value ${job.multipv}`)
    this.worker.postMessage(`position fen ${job.fen}${job.moves.length ? ` moves ${job.moves.join(' ')}` : ''}`)
    const lines = new Map<number, EngineLine>()
    for (const text of await this.send(job.go, line => line.startsWith('bestmove'))) {
      const info = parseInfo(text)
      if (info) lines.set(info.multipv, info.line)
    }
    return [...lines.keys()].sort((a, b) => a - b).map(k => lines.get(k)!)
  }
}

/** Finished searches kept for later analyses (a game analysed again, moves tried on the board), oldest dropped first. */
const KEEP = 20000

export class EnginePool {
  private slots: Slot[] = []
  private queue: Waiting[] = []
  private active = new Set<Waiting>()
  private running = new Map<string, Promise<EngineLine[]>>()
  private done = new Map<string, EngineLine[]>()
  private generation = 0

  private readonly makeWorker: () => EngineWorker
  readonly size: number
  private readonly hashMb: number

  constructor(makeWorker: () => EngineWorker, size: number, hashMb: number) {
    this.makeWorker = makeWorker
    this.size = size
    this.hashMb = hashMb
  }

  /** The lines of `job`, searched now (ahead of everything queued) unless already found or under way. */
  search(job: EngineJob): Promise<EngineLine[]> {
    return this.want({ ...job, urgent: true })
  }

  /** Queue `job` to search when an engine is free, after the urgent ones. */
  prefetch(job: EngineJob): void {
    this.want({ ...job, urgent: false }).catch(() => {}) // a prefetch nobody waits for can fail quietly
  }

  /** Stop every engine; the searches queued or under way fail with `reason`. Finished searches are kept, and engines
   * start again on the next search. */
  reset(reason: Error = new Error('The analysis was stopped.')): void {
    this.generation++
    const failed = [...this.queue, ...this.active]
    this.queue = []
    this.active.clear()
    for (const slot of this.slots) slot.worker.terminate()
    this.slots = []
    this.running.clear()
    for (const waiting of failed) waiting.reject(reason)
  }

  private want(job: EngineJob): Promise<EngineLine[]> {
    const found = this.done.get(job.key)
    if (found) return Promise.resolve(found)
    const under = this.running.get(job.key)
    if (under) {
      if (job.urgent) this.hurry(job.key)
      return under
    }
    const promise = new Promise<EngineLine[]>((resolve, reject) => {
      const waiting = { job, resolve, reject }
      if (job.urgent) this.queue.unshift(waiting)
      else this.queue.push(waiting)
    })
    this.running.set(job.key, promise)
    this.start()
    this.pump()
    return promise
  }

  /** Move a queued search to the front: someone now waits for it. */
  private hurry(key: string): void {
    const i = this.queue.findIndex(w => w.job.key === key)
    if (i > 0) this.queue.unshift(...this.queue.splice(i, 1))
  }

  private start(): void {
    while (this.slots.length < this.size) {
      const generation = this.generation
      this.slots.push(
        new Slot(
          this.makeWorker(),
          Math.max(16, Math.floor(this.hashMb / this.size)),
          () => {
            if (generation === this.generation) this.pump()
          },
          err => {
            // Nothing a dead engine was doing will finish: start over, failing what waits.
            if (generation === this.generation) this.reset(err)
          },
        ),
      )
    }
  }

  private pump(): void {
    for (const slot of this.slots) {
      if (slot.busy || !this.queue.length) continue
      const waiting = this.queue.shift()!
      slot.busy = true
      this.active.add(waiting)
      const generation = this.generation
      void slot.search(waiting.job).then(lines => {
        if (generation !== this.generation) return // stopped meanwhile: an unfinished search is not kept
        slot.busy = false
        this.active.delete(waiting)
        this.keep(waiting.job.key, lines)
        this.running.delete(waiting.job.key)
        waiting.resolve(lines)
        this.pump()
      })
    }
  }

  private keep(key: string, lines: EngineLine[]): void {
    this.done.set(key, lines)
    if (this.done.size > KEEP) this.done.delete(this.done.keys().next().value!)
  }
}
