import { describe, expect, it } from 'vitest'

import { EnginePool, parseInfo, type EngineJob, type EngineWorker } from './enginePool'

const job = (key: string, urgent = true): EngineJob => ({
  key,
  fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1',
  moves: key === 'e4' ? ['e2e4'] : [],
  multipv: 2,
  go: 'go depth 12',
  urgent,
})

/** A pretend Stockfish: answers `uci`/`isready`, and each `go` once the test calls finish(). */
class FakeEngine implements EngineWorker {
  onmessage: ((event: { data: unknown }) => void) | null = null
  onerror: ((event: unknown) => void) | null = null
  sent: string[] = []
  searching = false
  terminated = false

  postMessage(command: string): void {
    this.sent.push(command)
    if (command === 'uci') this.say('uciok')
    if (command === 'isready') this.say('readyok')
    if (command.startsWith('go')) this.searching = true
  }

  terminate(): void {
    this.terminated = true
  }

  finish(): void {
    this.searching = false
    this.say('info depth 12 seldepth 15 multipv 1 score cp 31 nodes 9 nps 1 pv e7e5 g1f3')
    this.say('info depth 12 seldepth 15 multipv 2 score mate -3 lowerbound nodes 9 pv c7c5')
    this.say('bestmove e7e5 ponder g1f3')
  }

  /** The position of the search under way. */
  get position(): string | undefined {
    return this.sent.filter(c => c.startsWith('position')).at(-1)
  }

  private say(line: string): void {
    queueMicrotask(() => this.onmessage?.({ data: line }))
  }
}

const tick = () => new Promise(resolve => setTimeout(resolve, 0))

function makePool(size: number) {
  const engines: FakeEngine[] = []
  const pool = new EnginePool(
    () => {
      const engine = new FakeEngine()
      engines.push(engine)
      return engine
    },
    size,
    128,
  )
  return { pool, engines }
}

describe('parseInfo', () => {
  it('reads depth, multipv, score and pv', () => {
    expect(parseInfo('info depth 16 seldepth 22 multipv 3 score cp -45 nodes 1 nps 2 hashfull 3 tbhits 0 time 4 pv d7d5 c2c4')).toEqual({
      multipv: 3,
      line: { pv: ['d7d5', 'c2c4'], depth: 16, cp: -45 },
    })
    expect(parseInfo('info depth 9 multipv 1 score mate 2 upperbound pv h5f7')?.line).toEqual({ pv: ['h5f7'], depth: 9, mate: 2 })
  })

  it('skips lines without a pv', () => {
    expect(parseInfo('info string NNUE evaluation using nn.nnue')).toBeNull()
    expect(parseInfo('info depth 1 currmove e2e4 currmovenumber 1')).toBeNull()
  })
})

describe('EnginePool', () => {
  it('sets each engine up, then searches the position it was given', async () => {
    const { pool, engines } = makePool(1)
    const lines = pool.search(job('e4'))
    await tick()
    const [engine] = engines
    expect(engine.sent.slice(0, 3)).toEqual(['uci', 'setoption name Hash value 128', 'isready'])
    expect(engine.position).toBe(`position fen ${job('e4').fen} moves e2e4`)
    expect(engine.sent).toContain('setoption name MultiPV value 2')
    engine.finish()
    expect(await lines).toEqual([
      { pv: ['e7e5', 'g1f3'], depth: 12, cp: 31 },
      { pv: ['c7c5'], depth: 12, mate: -3 },
    ])
  })

  it('clears the hash before a fresh search, and only then', async () => {
    const { pool, engines } = makePool(1)
    const plain = pool.search(job('e4'))
    await tick()
    expect(engines[0].sent).not.toContain('ucinewgame')
    engines[0].finish()
    await plain
    const fresh = pool.search({ ...job('fresh'), fresh: true })
    await tick()
    const sent = engines[0].sent
    expect(sent.indexOf('ucinewgame')).toBeGreaterThan(-1)
    expect(sent.indexOf('ucinewgame')).toBeLessThan(sent.lastIndexOf(engines[0].position!))
    engines[0].finish()
    expect(await fresh).toHaveLength(2)
  })

  it('runs a search someone waits for before the prefetched ones', async () => {
    const { pool, engines } = makePool(1)
    pool.prefetch(job('a', false))
    pool.prefetch(job('b', false))
    await tick()
    const urgent = pool.search({ ...job('c'), moves: ['g1f3'] })
    engines[0].finish() // 'a' was already under way
    await tick()
    expect(engines[0].position).toContain('g1f3')
    engines[0].finish()
    expect(await urgent).toHaveLength(2)
  })

  it('asks for a search once, and keeps its answer', async () => {
    const { pool, engines } = makePool(2)
    const first = pool.search(job('x'))
    const second = pool.search(job('x'))
    await tick()
    expect(engines.filter(e => e.searching)).toHaveLength(1)
    engines.find(e => e.searching)!.finish()
    expect(await first).toBe(await second)
    const go = engines.flatMap(e => e.sent).filter(c => c.startsWith('go')).length
    await pool.search(job('x'))
    expect(engines.flatMap(e => e.sent).filter(c => c.startsWith('go'))).toHaveLength(go)
  })

  it('reset stops the engines and fails what waits, but keeps finished searches', async () => {
    const { pool, engines } = makePool(1)
    const done = pool.search(job('done'))
    await tick()
    engines[0].finish()
    await done
    const running = pool.search(job('running'))
    const queued = pool.search(job('queued'))
    await tick()
    pool.reset()
    await expect(running).rejects.toThrow('stopped')
    await expect(queued).rejects.toThrow('stopped')
    expect(engines[0].terminated).toBe(true)
    expect(await pool.search(job('done'))).toHaveLength(2) // from memory: no new engine needed
    expect(engines).toHaveLength(1)
  })

  it('fails every waiting search when an engine dies', async () => {
    const { pool, engines } = makePool(1)
    const lines = pool.search(job('a'))
    await tick()
    engines[0].onerror?.(new Event('error'))
    await expect(lines).rejects.toThrow('stopped unexpectedly')
    const again = pool.search(job('a'))
    await tick()
    expect(engines).toHaveLength(2)
    engines[1].finish()
    expect(await again).toHaveLength(2)
  })
})
