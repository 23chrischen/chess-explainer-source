/// <reference types="node" />
import { existsSync, readFileSync } from 'node:fs'

import { describe, expect, it } from 'vitest'

import type { Classification, GameReport, MoveReport, MoveSkeleton } from '../types'
import {
  analysedErrors,
  countLabel,
  errorPlies,
  keyMomentPlies,
  keyMomentPosition,
  nextAction,
  nextError,
  nextKeyMoment,
  nextOfClass,
  nothingLeftMessage,
  railItems,
  startTarget,
  type NavInput,
} from './navigation'

const USER_GAME = '/tmp/claude-0/-home-user-chess-explainer/c0813104-f5a3-51c0-ad21-2552aa996233/scratchpad/samples/user_game.json'

const SYMBOLS: Partial<Record<Classification, string>> = { inaccuracy: '?!', mistake: '?', miss: '?', blunder: '??', great: '!', brilliant: '!!' }

function skeletonOf(n: number): MoveSkeleton[] {
  return Array.from({ length: n }, (_, i) => {
    const ply = i + 1
    const move_number = Math.ceil(ply / 2)
    return {
      ply,
      move_number,
      color: ply % 2 ? 'white' : 'black',
      san: `Nf${ply}`,
      uci: '',
      ref: ply % 2 ? `${move_number}.Nf${ply}` : `${move_number}...Nf${ply}`,
      fen_before: '',
      fen_after: '',
    } as MoveSkeleton
  })
}

function analysed(skeleton: MoveSkeleton[], classes: (Classification | undefined)[]): (MoveReport | undefined)[] {
  return skeleton.map((m, i) => {
    const cls = classes[i]
    return cls ? ({ ...m, classification: cls, symbol: SYMBOLS[cls] ?? '' } as MoveReport) : undefined
  })
}

// plies:            1       2       3       4             5       6          7       8          9        10      11         12      13 14 (not analysed)
const CLASSES: (Classification | undefined)[] = [
  'book', 'book', 'best', 'inaccuracy', 'good', 'mistake', 'best', 'blunder', 'great', 'miss', 'mistake', 'best', undefined, undefined,
]
const skeleton = skeletonOf(14)
const moves = analysed(skeleton, CLASSES)
const live: NavInput = { skeleton, moves } // still streaming: no report yet
const done: NavInput = { skeleton, moves, keyMoments: [7, 5, 8] } // indices of plies 8, 6 and 9, unsorted on purpose

describe('errors', () => {
  it('are the inaccuracies, mistakes, misses and blunders of either side that are analysed', () => {
    expect(errorPlies(live)).toEqual([4, 6, 8, 10, 11])
    expect(analysedErrors(live).map(m => m.classification)).toEqual(['inaccuracy', 'mistake', 'blunder', 'miss', 'mistake'])
  })

  it('are found strictly after the current ply, and strictly before it going back', () => {
    expect(nextError(live, 0)?.ply).toBe(4)
    expect(nextError(live, 3)?.ply).toBe(4)
    expect(nextError(live, 4)?.ply).toBe(6)
    expect(nextError(live, 5)?.ply).toBe(6)
    expect(nextError(live, 11)).toBeNull()
    expect(nextError(live, 13)).toBeNull()
    expect(nextError(live, 6, -1)?.ply).toBe(4)
    expect(nextError(live, 7, -1)?.ply).toBe(6)
    expect(nextError(live, 4, -1)).toBeNull()
    expect(nextError(live, 0, -1)).toBeNull()
  })

  it('carry the ref with and without the engine symbol', () => {
    expect(nextError(live, 7)).toEqual({ ply: 8, ref: '4...Nf8', refSymbol: '4...Nf8??', cls: 'blunder' })
  })

  it('skip moves that are not analysed yet', () => {
    const early = analysed(skeleton, ['best', 'best', undefined, 'blunder'])
    expect(nextError({ skeleton, moves: early }, 0)?.ply).toBe(4)
    expect(nextError({ skeleton, moves: early }, 2)?.ply).toBe(4)
    expect(nextError({ skeleton, moves: analysed(skeleton, ['best']) }, 0)).toBeNull()
  })
})

describe('key moments', () => {
  it('are the report\'s, in game order', () => {
    expect(keyMomentPlies(done)).toEqual([6, 8, 9])
    expect(nextKeyMoment(done, 0)?.ply).toBe(6)
    expect(nextKeyMoment(done, 6)?.ply).toBe(8)
    expect(nextKeyMoment(done, 9)).toBeNull()
    expect(nextKeyMoment(done, 9, -1)?.ply).toBe(8)
    expect(nextKeyMoment(done, 6, -1)).toBeNull()
  })

  it('are the mistakes so far while the report is not there yet', () => {
    expect(keyMomentPlies(live)).toEqual([4, 6, 8, 10, 11])
    expect(railItems(live).title).toBe('Mistakes so far')
    expect(railItems(done).title).toBe('Key moments')
  })

  it('give the rail its chips', () => {
    expect(railItems(done).items.map(i => [i.ply, i.ref, i.cls])).toEqual([
      [6, '3...Nf6', 'mistake'],
      [8, '4...Nf8', 'blunder'],
      [9, '5.Nf9', 'great'],
    ])
  })

  it('leave out one the analysis has not reached', () => {
    const partial: NavInput = { skeleton, moves: analysed(skeleton, CLASSES.slice(0, 6)), keyMoments: [5, 7] }
    expect(keyMomentPlies(partial)).toEqual([6])
  })

  it('say which one a move is: "Key moment 2 of 3"', () => {
    expect(keyMomentPosition(done, 8)).toEqual({ n: 2, of: 3 })
    expect(keyMomentPosition(done, 5)).toBeNull()
    expect(keyMomentPosition(live, 8)).toBeNull()
  })
})

describe('nextOfClass (a quality-table count)', () => {
  it('goes to the next move of that side and class after the current ply', () => {
    expect(nextOfClass(live, 0, 'white', 'mistake')?.ply).toBe(11)
    expect(nextOfClass(live, 0, 'black', 'mistake')?.ply).toBe(6)
    expect(nextOfClass(live, 0, 'black', 'blunder')).toMatchObject({ ply: 8, wrapped: false })
  })

  it('wraps to the first when there is none after, and says so', () => {
    expect(nextOfClass(live, 6, 'black', 'mistake')).toMatchObject({ ply: 6, wrapped: true })
    expect(nextOfClass(live, 11, 'white', 'mistake')).toMatchObject({ ply: 11, wrapped: true })
    const more = analysed(skeleton, ['best', 'best', 'blunder', 'best', 'best', 'best', 'blunder', 'best', 'blunder'])
    const nav: NavInput = { skeleton, moves: more }
    expect(nextOfClass(nav, 3, 'white', 'blunder')).toMatchObject({ ply: 7, wrapped: false })
    expect(nextOfClass(nav, 7, 'white', 'blunder')).toMatchObject({ ply: 9, wrapped: false })
    expect(nextOfClass(nav, 9, 'white', 'blunder')).toMatchObject({ ply: 3, wrapped: true })
  })

  it('does not mix up the sides, and is null when a side has none', () => {
    expect(nextOfClass(live, 0, 'white', 'blunder')).toBeNull()
    expect(nextOfClass(live, 0, 'black', 'great')).toBeNull()
    expect(nextOfClass(live, 0, 'white', 'great')?.ply).toBe(9)
  })
})

describe('startTarget ("Start the review")', () => {
  it('is the first key moment', () => {
    expect(startTarget(done)).toEqual({ ply: 6, ref: '3...Nf6', refSymbol: '3...Nf6?', cls: 'mistake' })
  })

  it('is the first error when there are no key moments, or the report is not there yet', () => {
    expect(startTarget(live)?.ply).toBe(4)
    expect(startTarget({ ...done, keyMoments: [] })?.ply).toBe(4)
  })

  it('is move 1 when the game has no errors yet, even if it is not analysed', () => {
    expect(startTarget({ skeleton, moves: analysed(skeleton, ['best', 'best']) })).toMatchObject({ ply: 1, ref: '1.Nf1', refSymbol: '1.Nf1' })
    expect(startTarget({ skeleton, moves: new Array(14).fill(undefined) })).toEqual({ ply: 1, ref: '1.Nf1', refSymbol: '1.Nf1', cls: undefined })
  })

  it('is null for a game without moves', () => {
    expect(startTarget({ skeleton: [], moves: [] })).toBeNull()
  })
})

describe('nextAction (Next mistake / Back to overview)', () => {
  it('offers the next mistake while there is one', () => {
    const action = nextAction(done, 4)
    expect(action).toMatchObject({ kind: 'mistake', label: 'Next mistake · 3...Nf6?' })
    expect(action.kind === 'mistake' && action.target.ply).toBe(6)
  })

  it('goes back to the overview when no mistake is left in a game that has some', () => {
    expect(nextAction(done, 11)).toEqual({ kind: 'overview', label: 'Back to overview' })
    expect(nextAction(live, 12)).toEqual({ kind: 'overview', label: 'Back to overview' })
  })

  it('offers the next key moment in a game without any mistakes, then the overview', () => {
    const clean: NavInput = { skeleton, moves: analysed(skeleton, ['best', 'brilliant', 'best', 'great', 'best']), keyMoments: [1, 3] }
    expect(nextAction(clean, 0)).toMatchObject({ kind: 'keyMoment', label: 'Next key moment · 1...Nf2!!' })
    expect(nextAction(clean, 2)).toMatchObject({ kind: 'keyMoment', label: 'Next key moment · 2...Nf4!' })
    expect(nextAction(clean, 4)).toEqual({ kind: 'overview', label: 'Back to overview' })
    expect(nextAction({ ...clean, keyMoments: [] }, 0)).toEqual({ kind: 'overview', label: 'Back to overview' })
  })
})

describe('announcements when nothing is left', () => {
  const real = skeletonOf(60)
  it('names where the search started', () => {
    expect(nothingLeftMessage('mistake', 1, 53, real)).toBe('No more mistakes after 27.Nf53.')
    expect(nothingLeftMessage('mistake', -1, 17, real)).toBe('No mistakes before 9.Nf17.')
    expect(nothingLeftMessage('keyMoment', 1, 53, real)).toBe('No more key moments.')
    expect(nothingLeftMessage('keyMoment', -1, 53, real)).toBe('No more key moments.')
  })

  it('has words for the start of the game', () => {
    expect(nothingLeftMessage('mistake', 1, 0, real)).toBe('No mistakes found.')
    expect(nothingLeftMessage('mistake', -1, 0, real)).toBe('No mistakes before the start.')
  })

  it('writes a count\'s accessible name', () => {
    expect(countLabel('white', 'mistake', 2)).toBe("White's mistakes: 2. Go to the next one.")
    expect(countLabel('black', 'miss', 1)).toBe("Black's misses: 1. Go to the next one.")
    expect(countLabel('black', 'best', 12)).toBe("Black's best moves: 12. Go to the next one.")
  })
})

describe.skipIf(!existsSync(USER_GAME))('on the owner\'s game', () => {
  const report = JSON.parse(existsSync(USER_GAME) ? readFileSync(USER_GAME, 'utf8') : '{}') as GameReport
  const nav: NavInput = { skeleton: report.moves, moves: report.moves, keyMoments: report.key_moments }

  it('starts the review at 10...f6?', () => {
    expect(startTarget(nav)).toMatchObject({ ply: 20, refSymbol: '10...f6?' })
  })

  it('visits every error once with N, in order', () => {
    const seen: number[] = []
    for (let t = nextError(nav, 0); t; t = nextError(nav, t.ply)) seen.push(t.ply)
    expect(seen).toEqual(report.moves.filter(m => ['inaccuracy', 'mistake', 'miss', 'blunder'].includes(m.classification)).map(m => m.ply))
    expect(seen.length).toBeGreaterThan(3)
  })

  it('visits the key moments with ]', () => {
    const seen: number[] = []
    for (let t = nextKeyMoment(nav, 0); t; t = nextKeyMoment(nav, t.ply)) seen.push(t.ply)
    expect(seen).toEqual(report.key_moments.map(i => i + 1))
  })
})
