import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { GameReport } from '../types'
import {
  analysisKey,
  clearRecent,
  findAnalysis,
  gameId,
  loadAdviceStyle,
  loadArrows,
  loadPerspective,
  loadRecent,
  loadShortcuts,
  removeRecent,
  saveAdviceStyle,
  saveArrows,
  savePerspective,
  saveRecent,
  saveShortcuts,
  storageAvailable,
} from './storage'

class FakeStorage {
  data = new Map<string, string>()
  quota = Infinity
  getItem = (k: string) => this.data.get(k) ?? null
  setItem = (k: string, v: string) => {
    if (v.length > this.quota) throw new DOMException('full', 'QuotaExceededError')
    this.data.set(k, v)
  }
  removeItem = (k: string) => void this.data.delete(k)
}

let store: FakeStorage
beforeEach(() => {
  store = new FakeStorage()
  vi.stubGlobal('localStorage', store)
})
afterEach(() => vi.unstubAllGlobals())

function reportOf(white: string, uci = 'e2e4'): GameReport {
  return { headers: { White: white, Black: 'B', Date: '2025.01.01' }, moves: [{ uci }], white: {}, black: {} } as unknown as GameReport
}

describe('storageAvailable', () => {
  it('is true when storage works, and leaves nothing behind', () => {
    expect(storageAvailable()).toBe(true)
    expect(store.data.size).toBe(0)
  })

  it('is false when storage throws (blocked site data)', () => {
    vi.stubGlobal('localStorage', {
      getItem: () => { throw new DOMException('blocked', 'SecurityError') },
      setItem: () => { throw new DOMException('blocked', 'SecurityError') },
      removeItem: () => { throw new DOMException('blocked', 'SecurityError') },
    })
    expect(storageAvailable()).toBe(false)
  })

  it('is false when there is no localStorage at all', () => {
    vi.stubGlobal('localStorage', undefined)
    expect(storageAvailable()).toBe(false)
  })
})

describe('preferences', () => {
  it('default to neutral, arrows on and shortcuts on', () => {
    expect(loadPerspective()).toBeNull()
    expect(loadArrows()).toBe(true)
    expect(loadShortcuts()).toBe(true)
  })

  it("default to \"Moves I'd find\" advice and keep a saved style", () => {
    expect(loadAdviceStyle()).toBe('easy')
    saveAdviceStyle('balanced')
    expect(loadAdviceStyle()).toBe('balanced')
  })

  it('round-trip, under the keys the spec names', () => {
    savePerspective('black')
    saveArrows(false)
    saveShortcuts(false)
    expect(store.data.get('chess-explainer:perspective')).toBe('black')
    expect(store.data.get('chess-explainer:arrows')).toBe('off')
    expect(store.data.get('chess-explainer:shortcuts')).toBe('off')
    expect(loadPerspective()).toBe('black')
    expect(loadArrows()).toBe(false)
    expect(loadShortcuts()).toBe(false)
    savePerspective(null)
    expect(store.data.get('chess-explainer:perspective')).toBe('neutral')
    expect(loadPerspective()).toBeNull()
    saveArrows(true)
    expect(loadArrows()).toBe(true)
  })

  it('fall back to the defaults for junk', () => {
    store.setItem('chess-explainer:perspective', 'purple')
    store.setItem('chess-explainer:arrows', 'maybe')
    expect(loadPerspective()).toBeNull()
    expect(loadArrows()).toBe(true)
  })

  it('never throw when storage is blocked', () => {
    vi.stubGlobal('localStorage', undefined)
    expect(() => { savePerspective('white'); saveArrows(false); saveShortcuts(false) }).not.toThrow()
    expect(loadPerspective()).toBeNull()
    expect(loadShortcuts()).toBe(true)
  })
})

describe('recent games', () => {
  it('keeps the newest first with the point of view they were opened with', () => {
    saveRecent(reportOf('A'), 'white')
    saveRecent(reportOf('B', 'd2d4'))
    const list = loadRecent()
    expect(list.map(g => g.report.headers.White)).toEqual(['B', 'A'])
    expect(list[1].perspective).toBe('white')
    expect(list[0].perspective).toBeNull()
  })

  it('moves a game opened again to the top instead of duplicating it', () => {
    saveRecent(reportOf('A'))
    saveRecent(reportOf('B', 'd2d4'))
    saveRecent(reportOf('A'), 'black')
    const list = loadRecent()
    expect(list.map(g => g.report.headers.White)).toEqual(['A', 'B'])
    expect(list[0].perspective).toBe('black')
    expect(list[0].id).toBe(gameId(reportOf('A')))
  })

  it('holds the 5 most recent, dropping the oldest', () => {
    for (let i = 0; i < 12; i++) saveRecent(reportOf(`P${i}`, `a2a${i}`))
    expect(loadRecent()).toHaveLength(5)
    expect(loadRecent().map(g => g.report.headers.White)).toEqual(['P11', 'P10', 'P9', 'P8', 'P7'])
  })

  it('finds a saved analysis by what was asked for', () => {
    const report = reportOf('A')
    const key = analysisKey(report, { perspective: 'white' }, 'server')
    saveRecent(report, 'white', key)
    saveRecent(reportOf('B', 'd2d4'))
    expect(findAnalysis(key)?.report.headers.White).toBe('A')
    expect(findAnalysis(analysisKey(reportOf('C'), { perspective: 'white' }, 'server'))).toBeUndefined()
  })

  it('keys on everything that changes the analysis, and nothing else', () => {
    const report = reportOf('A')
    const base = analysisKey(report, { perspective: 'white' }, 'server')
    expect(analysisKey(reportOf('A'), { perspective: 'white' }, 'server')).toBe(base)
    expect(analysisKey(reportOf('A', 'd2d4'), { perspective: 'white' }, 'server')).not.toBe(base)
    expect(analysisKey(report, { perspective: 'black' }, 'server')).not.toBe(base)
    expect(analysisKey(report, { perspective: null }, 'server')).not.toBe(base)
    expect(analysisKey(report, { perspective: 'white' }, 'browser')).not.toBe(base)
    expect(analysisKey(report, { perspective: 'white', ratings: { white: { rating: 1500, pool: 'lichess_rapid' } } }, 'server')).not.toBe(base)
    const rated = { ...report, headers: { ...report.headers, WhiteElo: '1800' } }
    expect(analysisKey(rated, { perspective: 'white' }, 'server')).not.toBe(base)
  })

  it('drops the oldest games when storage is full, and says whether it kept this one', () => {
    store.quota = 500
    const big = (name: string) => ({ ...reportOf(name), summary: 'x'.repeat(150) }) as GameReport
    expect(saveRecent(big('A'))).toBe(true)
    expect(saveRecent(big('B'))).toBe(true)
    expect(saveRecent(big('C'))).toBe(true)
    const names = loadRecent().map(g => g.report.headers.White)
    expect(names[0]).toBe('C')
    expect(names.length).toBeLessThan(3)
    store.quota = 10
    expect(saveRecent(big('D'))).toBe(false)
  })

  it('removes one game or the whole list', () => {
    saveRecent(reportOf('A'))
    saveRecent(reportOf('B', 'd2d4'))
    removeRecent(gameId(reportOf('A')))
    expect(loadRecent().map(g => g.report.headers.White)).toEqual(['B'])
    clearRecent()
    expect(loadRecent()).toEqual([])
  })

  it('reads damaged storage as an empty list', () => {
    store.setItem('chess-explainer:recent:v1', '{not json')
    expect(loadRecent()).toEqual([])
    store.setItem('chess-explainer:recent:v1', JSON.stringify([{ id: 'x' }, null, 5]))
    expect(loadRecent()).toEqual([])
  })
})
