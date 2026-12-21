import { describe, expect, it } from 'vitest'

import { FILE_ROUTE, formatRoute, HOME, isRestorable, LIVE_ROUTE, parseRoute, recentRoute, sameScreen, sampleRoute, withPly } from './route'

describe('parseRoute', () => {
  it('reads Home from an empty hash, "#" and "#/"', () => {
    expect(parseRoute('')).toEqual(HOME)
    expect(parseRoute('#')).toEqual(HOME)
    expect(parseRoute('#/')).toEqual(HOME)
  })

  it('reads a sample and a recent game with their ply', () => {
    expect(parseRoute('#/sample/opera/17')).toEqual({ view: 'review', source: 'sample', id: 'opera', ply: 17 })
    expect(parseRoute('#/g/k3x9a/0')).toEqual({ view: 'review', source: 'recent', id: 'k3x9a', ply: 0 })
  })

  it('still opens the older #/recent/ form', () => {
    expect(parseRoute('#/recent/k3x9a/5')).toEqual({ view: 'review', source: 'recent', id: 'k3x9a', ply: 5 })
  })

  it('reads the overview opened over a move, but not over the start', () => {
    expect(parseRoute('#/g/k3x9a/34/overview')).toEqual({ view: 'review', source: 'recent', id: 'k3x9a', ply: 34, overview: true })
    expect(parseRoute('#/sample/opera/0/overview')).toEqual(sampleRoute('opera', 0))
    expect(parseRoute('#/sample/opera/3/other')).toEqual(sampleRoute('opera', 3))
  })

  it('opens at the overview when the ply is missing or not a number', () => {
    expect(parseRoute('#/sample/opera')).toMatchObject({ ply: 0 })
    expect(parseRoute('#/sample/opera/')).toMatchObject({ ply: 0 })
    expect(parseRoute('#/sample/opera/x')).toMatchObject({ ply: 0 })
    expect(parseRoute('#/sample/opera/-3')).toMatchObject({ ply: 0 })
  })

  it('reads the two routes that cannot be restored', () => {
    expect(parseRoute('#/report')).toEqual(FILE_ROUTE)
    expect(parseRoute('#/live')).toEqual(LIVE_ROUTE)
  })

  it('sends anything else to Home, including ids that are not safe', () => {
    expect(parseRoute('#/nowhere')).toEqual(HOME)
    expect(parseRoute('#/sample')).toEqual(HOME)
    expect(parseRoute('#/sample/../etc/3')).toEqual(HOME)
    expect(parseRoute('#/sample/a b/3')).toEqual(HOME)
  })

  it('ignores a query string and a trailing slash', () => {
    expect(parseRoute('#/sample/opera/4?x=1')).toMatchObject({ id: 'opera', ply: 4 })
    expect(parseRoute('#/live/')).toEqual(LIVE_ROUTE)
  })
})

describe('formatRoute', () => {
  it('writes every route as the hash it parses from', () => {
    for (const route of [HOME, sampleRoute('century', 35), recentRoute('abc', 0), withPly(recentRoute('abc'), 12, true), FILE_ROUTE, LIVE_ROUTE]) {
      expect(parseRoute(formatRoute(route))).toEqual(route)
    }
  })

  it('writes the documented forms', () => {
    expect(formatRoute(HOME)).toBe('#/')
    expect(formatRoute(sampleRoute('opera', 17))).toBe('#/sample/opera/17')
    expect(formatRoute(recentRoute('k3x9a'))).toBe('#/g/k3x9a/0')
    expect(formatRoute(withPly(sampleRoute('opera'), 19, true))).toBe('#/sample/opera/19/overview')
    expect(formatRoute(FILE_ROUTE)).toBe('#/report')
    expect(formatRoute(LIVE_ROUTE)).toBe('#/live')
  })
})

describe('withPly', () => {
  it('moves the ply of a restorable route', () => {
    expect(withPly(sampleRoute('opera', 1), 9)).toEqual(sampleRoute('opera', 9))
    expect(withPly(recentRoute('k', 1), 2)).toEqual(recentRoute('k', 2))
  })

  it('opens or closes the overview over the move', () => {
    expect(withPly(sampleRoute('opera', 1), 9, true)).toEqual({ ...sampleRoute('opera', 9), overview: true })
    expect(withPly(withPly(sampleRoute('opera'), 9, true), 9)).toEqual(sampleRoute('opera', 9))
    expect(withPly(sampleRoute('opera', 9), 0, true)).toEqual(sampleRoute('opera', 0))
  })

  it('leaves the others alone: a reload goes to Home, so a ply would mislead', () => {
    expect(withPly(LIVE_ROUTE, 9)).toBe(LIVE_ROUTE)
    expect(withPly(FILE_ROUTE, 9)).toBe(FILE_ROUTE)
    expect(withPly(HOME, 9)).toBe(HOME)
    expect(isRestorable(LIVE_ROUTE)).toBe(false)
  })
})

describe('sameScreen', () => {
  it('compares the game, not the ply', () => {
    expect(sameScreen(sampleRoute('opera', 1), sampleRoute('opera', 20))).toBe(true)
    expect(sameScreen(sampleRoute('opera', 1), sampleRoute('century', 1))).toBe(false)
    expect(sameScreen(sampleRoute('opera', 1), recentRoute('opera', 1))).toBe(false)
    expect(sameScreen(HOME, HOME)).toBe(true)
    expect(sameScreen(HOME, LIVE_ROUTE)).toBe(false)
  })
})
