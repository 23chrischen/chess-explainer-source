import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { GameReport, MoveReport, StreamEvent } from '../types'
import { AnalyseError } from './api'
import { QUEUED_MS, parseSimulateParams, simulateAnalysis, type SimulateOptions } from './simulate'

const moves = Array.from({ length: 6 }, (_, i) => ({
  ply: i + 1,
  move_number: Math.ceil((i + 1) / 2),
  color: i % 2 ? 'black' : 'white',
  san: 'e4',
  uci: 'e2e4',
  ref: `${Math.ceil((i + 1) / 2)}.e4`,
  fen_before: 'a',
  fen_after: 'b',
  short: '',
  long: '',
})) as unknown as MoveReport[]
const report = { headers: { White: 'A', Black: 'B' }, engine: 'SF', depth: 'd', moves, white: {}, black: {} } as unknown as GameReport

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

/** Run a simulation to its end, collecting events and how the promise settled. */
async function simulate(options: SimulateOptions | number = { msPerMove: 100 }) {
  const events: StreamEvent[] = []
  const at: number[] = []
  const started = Date.now()
  const controller = new AbortController()
  const promise = simulateAnalysis(report, e => { events.push(e); at.push(Date.now() - started) }, controller.signal, options)
  let settled: 'resolved' | { rejected: unknown } | undefined
  promise.then(() => (settled = 'resolved'), error => (settled = { rejected: error }))
  await vi.advanceTimersByTimeAsync(60_000)
  return { events, at, settled, controller, promise }
}

describe('simulateAnalysis', () => {
  it('streams start, every move in order, then the report', async () => {
    const { events, settled } = await simulate()
    expect(events.map(e => e.type)).toEqual(['start', ...moves.map(() => 'move'), 'report'])
    expect(events.filter((e): e is Extract<StreamEvent, { type: 'move' }> => e.type === 'move').map(e => e.move.ply)).toEqual([1, 2, 3, 4, 5, 6])
    expect(settled).toBe('resolved')
  })

  it('starts at once, with the skeleton of every move and nothing analysed', async () => {
    const { events, at } = await simulate()
    expect(at[0]).toBe(0)
    const start = events[0] as Extract<StreamEvent, { type: 'start' }>
    expect(start.total).toBe(6)
    expect(start.moves.map(m => m.ref)).toEqual(moves.map(m => m.ref))
    expect(start.moves[0]).not.toHaveProperty('short')
  })

  it('paces moves by msPerMove, still in order', async () => {
    const { at } = await simulate({ msPerMove: 200 })
    const moveTimes = at.slice(1, 7)
    expect(moveTimes[0]).toBeGreaterThanOrEqual(200)
    expect(moveTimes).toEqual([...moveTimes].sort((a, b) => a - b))
    expect(at[7]).toBeGreaterThanOrEqual(200 * 8)
  })

  it('accepts a bare number for msPerMove, as before', async () => {
    const { events } = await simulate(50)
    expect(events.at(-1)?.type).toBe('report')
  })

  it('queues like the server: start, then queued, then the moves after a pause', async () => {
    const { events, at } = await simulate({ msPerMove: 100, queued: true })
    expect(events[0].type).toBe('start')
    expect(events[1].type).toBe('queued')
    expect(events[2].type).toBe('move')
    expect(at[0]).toBe(0)
    expect(at[1]).toBe(0)
    expect(at[2]).toBeGreaterThan(QUEUED_MS)
    expect(events.at(-1)?.type).toBe('report')
  })

  it('fails after failAt moves: an error event, then the stream ends without a report', async () => {
    const { events, settled } = await simulate({ msPerMove: 100, failAt: 3 })
    expect(events.map(e => e.type)).toEqual(['start', 'move', 'move', 'move', 'error'])
    expect(events.at(-1)).toMatchObject({ type: 'error' })
    expect(settled).toBe('resolved')
  })

  it('drops the connection after dropAt moves: the promise rejects with a connection error', async () => {
    const { events, settled } = await simulate({ msPerMove: 100, dropAt: 2 })
    expect(events.map(e => e.type)).toEqual(['start', 'move', 'move'])
    expect(settled).toMatchObject({ rejected: expect.any(AnalyseError) })
    expect((settled as { rejected: AnalyseError }).rejected.kind).toBe('connection')
  })

  it('fails or drops at 0 before any move, and past the end means no failure', async () => {
    expect((await simulate({ msPerMove: 100, failAt: 0 })).events.map(e => e.type)).toEqual(['start', 'error'])
    expect((await simulate({ msPerMove: 100, dropAt: 0 })).events.map(e => e.type)).toEqual(['start'])
    expect((await simulate({ msPerMove: 100, failAt: 99 })).events.at(-1)?.type).toBe('report')
  })

  it('takes whichever of failAt and dropAt comes first', async () => {
    const early = await simulate({ msPerMove: 100, failAt: 4, dropAt: 2 })
    expect(early.events.map(e => e.type)).toEqual(['start', 'move', 'move'])
    const late = await simulate({ msPerMove: 100, failAt: 2, dropAt: 4 })
    expect(late.events.at(-1)?.type).toBe('error')
  })

  it('stops when aborted, and rejects with an AbortError', async () => {
    const events: StreamEvent[] = []
    const controller = new AbortController()
    const promise = simulateAnalysis(report, e => events.push(e), controller.signal, { msPerMove: 100 })
    const outcome = promise.then(() => 'resolved', (e: unknown) => (e as Error).name)
    await vi.advanceTimersByTimeAsync(250)
    controller.abort()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(await outcome).toBe('AbortError')
    const count = events.length
    expect(count).toBeLessThan(8)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(events).toHaveLength(count)
  })

  it('rejects at once when the signal is already aborted', async () => {
    const controller = new AbortController()
    controller.abort()
    const events: StreamEvent[] = []
    await expect(simulateAnalysis(report, e => events.push(e), controller.signal)).rejects.toMatchObject({ name: 'AbortError' })
    expect(events).toEqual([])
  })
})

describe('parseSimulateParams', () => {
  it('reads the id and the options from the query string', () => {
    expect(parseSimulateParams('?simulate=user_game&failAt=24')).toEqual({ id: 'user_game', options: { failAt: 24 } })
    expect(parseSimulateParams('?simulate=opera&ms=300&queued=1&dropAt=10')).toEqual({
      id: 'opera',
      options: { msPerMove: 300, queued: true, dropAt: 10 },
    })
    expect(parseSimulateParams('?simulate=opera')).toEqual({ id: 'opera', options: {} })
  })

  it('ignores what it cannot use', () => {
    expect(parseSimulateParams('')).toBeNull()
    expect(parseSimulateParams('?foo=1')).toBeNull()
    expect(parseSimulateParams('?simulate=../etc')).toBeNull()
    expect(parseSimulateParams('?simulate=opera&failAt=soon&ms=0&queued=0')).toEqual({ id: 'opera', options: {} })
    expect(parseSimulateParams('?simulate=opera&failAt=0')).toEqual({ id: 'opera', options: { failAt: 0 } })
  })
})
