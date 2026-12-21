import { afterEach, describe, expect, it, vi } from 'vitest'

import type { StreamEvent } from '../types'
import { AnalyseError, analyse, fetchStatus, isAbort } from './api'

const enc = new TextEncoder()

/** A streaming response made of the given chunks, in order. */
function streamOf(chunks: (string | Error)[], init: ResponseInit = { status: 200 }): Response {
  let i = 0
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      if (i >= chunks.length) return controller.close()
      const chunk = chunks[i++]
      if (chunk instanceof Error) controller.error(chunk)
      else controller.enqueue(enc.encode(chunk))
    },
  })
  return new Response(body, init)
}

const line = (event: StreamEvent) => `${JSON.stringify(event)}\n`
const START: StreamEvent = { type: 'start', headers: {}, total: 1, engine: 'SF', settings: 'd', moves: [] }
const REPORT = { type: 'report', report: {} } as unknown as StreamEvent

function mockFetch(response: Response | Error) {
  const fn = vi.fn(async () => {
    if (response instanceof Error) throw response
    return response
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

async function run(response: Response | Error) {
  mockFetch(response)
  const events: StreamEvent[] = []
  const result = await analyse({ pgn: '1. e4' }, e => events.push(e)).then(
    () => 'ok' as const,
    (err: unknown) => err,
  )
  return { events, result }
}

afterEach(() => vi.unstubAllGlobals())

describe('analyse', () => {
  it('posts the pgn, the game number and the point of view', async () => {
    const fn = mockFetch(streamOf([line(START), line(REPORT)]))
    await analyse({ pgn: '1. e4', game: 3, perspective: 'black' }, () => {})
    const [url, init] = fn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('api/analyse')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ pgn: '1. e4', game: 3, perspective: 'black' })
    mockFetch(streamOf([line(START), line(REPORT)]))
    await analyse({ pgn: 'x' }, () => {})
    expect(JSON.parse(((fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][1] as RequestInit).body as string)).toEqual({ pgn: 'x', game: 1, perspective: null })
  })

  it("sends the reader's rating when given", async () => {
    const fn = mockFetch(streamOf([line(START), line(REPORT)]))
    await analyse({ pgn: '1. e4', perspective: 'white', ratings: { white: { rating: 1450, pool: 'chesscom_rapid' } } }, () => {})
    const [, init] = fn.mock.calls[0] as unknown as [string, RequestInit]
    expect(JSON.parse(init.body as string)).toEqual({
      pgn: '1. e4',
      game: 1,
      perspective: 'white',
      ratings: { white: { rating: 1450, pool: 'chesscom_rapid' } },
    })
  })

  it('delivers events in order, even when a chunk splits a line', async () => {
    const text = line(START) + line(REPORT)
    const cut = text.indexOf('"engine"')
    const { events, result } = await run(streamOf([text.slice(0, cut), text.slice(cut, cut + 7), text.slice(cut + 7)]))
    expect(result).toBe('ok')
    expect(events.map(e => e.type)).toEqual(['start', 'report'])
  })

  it('reads a last line that has no newline', async () => {
    const { events, result } = await run(streamOf([line(START), JSON.stringify(REPORT)]))
    expect(result).toBe('ok')
    expect(events.map(e => e.type)).toEqual(['start', 'report'])
  })

  it('finishes normally after an error event (the server ends its stream there)', async () => {
    const { events, result } = await run(streamOf([line(START), line({ type: 'error', message: 'boom' })]))
    expect(result).toBe('ok')
    expect(events[1]).toEqual({ type: 'error', message: 'boom' })
  })

  it('says the server answered, verbatim, for a 4xx with a message', async () => {
    const { result } = await run(new Response(JSON.stringify({ error: 'That PGN has no moves.' }), { status: 400 }))
    expect(result).toBeInstanceOf(AnalyseError)
    expect((result as AnalyseError).message).toBe('That PGN has no moves.')
    expect((result as AnalyseError).kind).toBe('server')
  })

  it('has a generic message for an answer without one', async () => {
    const { result } = await run(new Response('<html>', { status: 502 }))
    expect((result as AnalyseError).message).toBe('The server answered 502.')
  })

  it('reports an unreachable server as a connection problem', async () => {
    const { result } = await run(new TypeError('Failed to fetch'))
    expect(result).toBeInstanceOf(AnalyseError)
    expect((result as AnalyseError).kind).toBe('connection')
    expect((result as AnalyseError).message).toContain('chess-explainer serve')
  })

  it('reports a stream that breaks as a lost connection', async () => {
    const { events, result } = await run(streamOf([line(START), new Error('reset')]))
    expect(events.map(e => e.type)).toEqual(['start'])
    expect((result as AnalyseError).kind).toBe('connection')
    expect((result as AnalyseError).message).toBe('The connection to the server was lost during the analysis.')
  })

  it('reports a stream that closes before report or error as a lost connection', async () => {
    const { events, result } = await run(streamOf([line(START), line({ type: 'queued' })]))
    expect(events).toHaveLength(2)
    expect((result as AnalyseError).kind).toBe('connection')
    const empty = await run(streamOf([]))
    expect((empty.result as AnalyseError).kind).toBe('connection')
  })

  it('treats a line that is not JSON as a server problem', async () => {
    const { result } = await run(streamOf([line(START), 'garbage\n']))
    expect((result as AnalyseError).kind).toBe('server')
  })

  it('passes an abort through untouched', async () => {
    const abort = new DOMException('Aborted', 'AbortError')
    const { result } = await run(abort)
    expect(isAbort(result)).toBe(true)
    const midStream = await run(streamOf([line(START), abort]))
    expect(isAbort(midStream.result)).toBe(true)
  })
})

describe('fetchStatus', () => {
  it('reads the status, and is null without a server', async () => {
    mockFetch(new Response(JSON.stringify({ ok: true, engine: 'SF' }), { headers: { 'Content-Type': 'application/json' } }))
    expect(await fetchStatus()).toEqual({ ok: true, engine: 'SF' })
    mockFetch(new Response('<!doctype html>', { headers: { 'Content-Type': 'text/html' } })) // a static host's fallback page
    expect(await fetchStatus()).toBeNull()
    mockFetch(new Response('no', { status: 404 }))
    expect(await fetchStatus()).toBeNull()
    mockFetch(new TypeError('offline'))
    expect(await fetchStatus()).toBeNull()
  })
})
