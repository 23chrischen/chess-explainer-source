/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import type { GameReport } from '../types'
import { lineFromUcis } from './moveLinks'
import { FIRST_STEP_MS, STEP_MS, boardLabel, gameView, moveAt, previewView, type LinePreview } from './useReview'

const load = (name: string) =>
  JSON.parse(readFileSync(fileURLToPath(new URL(`../../public/samples/${name}.json`, import.meta.url)), 'utf8')) as GameReport
const opera = load('opera')
const sk = opera.moves
const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

describe('timing (§5.3)', () => {
  it('waits 280 ms before the first step, then 520 ms between steps', () => {
    expect(FIRST_STEP_MS).toBe(280)
    expect(STEP_MS).toBe(520)
  })
})

describe('gameView', () => {
  it('is the starting position at ply 0 and for an empty game', () => {
    expect(gameView(sk, 0)).toEqual({ fen: sk[0].fen_before, check: false, turnColor: 'white' })
    expect(gameView([], 0).fen).toBe(START)
    expect(gameView(sk, 999).fen).toBe(sk[0].fen_before) // out of range
  })

  it('shows the position after the move, its last move, check and who is to move', () => {
    const view = gameView(sk, 1)
    expect(view).toMatchObject({ fen: sk[0].fen_after, lastMove: ['e2', 'e4'], check: false, turnColor: 'black' })
    expect(view.end).toBeUndefined()
    expect(view.matedKing).toBeUndefined()
    const checking = sk.find(m => m.san.endsWith('+'))!
    expect(gameView(sk, checking.ply)).toMatchObject({ check: true, turnColor: checking.color === 'white' ? 'black' : 'white' })
  })

  it('marks the mated king on the move that delivered mate', () => {
    const last = gameView(sk, sk.length)
    expect(sk[sk.length - 1].san.endsWith('#')).toBe(true)
    expect(last).toMatchObject({ check: true, end: 'checkmate', matedKing: 'e8', turnColor: 'black' })
  })

  it('only looks for a stalemate at the end of the game', () => {
    expect(gameView(sk, 10).end).toBeUndefined()
  })
})

describe('previewView', () => {
  const ply = 19 // 10.Nxb5: the played game
  const move = sk[ply - 1]
  const better = lineFromUcis(move.fen_before, move.ply, ['c3b5', 'c6b5'], 'better', move.ref, sk)
  const at = (index: number): LinePreview => ({ line: better, index, target: index })

  it('starts from the line\'s position, with the game\'s last move when it comes from the game', () => {
    const view = previewView(sk, at(-1))
    expect(view).toMatchObject({ fen: move.fen_before, turnColor: 'white' })
    expect(view.lastMove).toEqual([sk[ply - 2].uci.slice(0, 2), sk[ply - 2].uci.slice(2, 4)])
    expect(view.end).toBeUndefined()
  })

  it('shows each step with its own last move and check', () => {
    expect(previewView(sk, at(0))).toMatchObject({ fen: better.steps[0].fen, lastMove: ['c3', 'b5'], turnColor: 'black' })
    expect(previewView(sk, at(1))).toMatchObject({ fen: better.steps[1].fen, lastMove: ['c6', 'b5'], turnColor: 'white' })
  })

  it('has no last move at the start of a line that is not from the game', () => {
    const elsewhere = lineFromUcis('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1', 99, ['e2e4'], 'threat', '', sk)
    // Not a position the game reached after a move, except the start; ply 99 has no predecessor.
    expect(previewView(sk, { line: elsewhere, index: -1, target: -1 }).lastMove).toBeUndefined()
  })

  it('flags checkmate on the step that ends a line, with the mated king', () => {
    const fools = lineFromUcis('rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2', 4, ['d8h4'], 'line', '', sk)
    expect(previewView(sk, { line: fools, index: 0, target: 0 })).toMatchObject({
      end: 'checkmate',
      matedKing: 'e1',
      check: true,
      turnColor: 'white',
    })
  })

  it('stays inside the line when the index is past its end', () => {
    expect(previewView(sk, at(9)).fen).toBe(better.steps[1].fen)
  })
})

describe('moveAt', () => {
  it('is the analysed move at a ply, and nothing at ply 0 or before analysis', () => {
    expect(moveAt(opera.moves, 0)).toBeUndefined()
    expect(moveAt(opera.moves, 1)?.ref).toBe('1.e4')
    expect(moveAt([undefined, opera.moves[1]], 1)).toBeUndefined()
  })
})

describe('boardLabel (§4.1)', () => {
  it('describes the game position', () => {
    expect(boardLabel(sk, 0, gameView(sk, 0))).toBe('Starting position, White to move.')
    expect(boardLabel(sk, 1, gameView(sk, 1))).toBe('Position after 1.e4, Black to move.')
    expect(boardLabel(sk, 2, gameView(sk, 2))).toBe('Position after 1...e5, White to move.')
    const n = sk.length
    expect(boardLabel(sk, n, gameView(sk, n))).toBe(`Position after ${sk[n - 1].ref}. Black is checkmated.`)
  })

  it('describes a position in a line', () => {
    const move = sk[18]
    const line = lineFromUcis(move.fen_before, move.ply, ['c3b5', 'c6b5'], 'better', move.ref, sk)
    const at = (index: number): LinePreview => ({ line, index, target: index })
    expect(boardLabel(sk, 19, previewView(sk, at(-1)), at(-1))).toBe('Line start position, White to move.')
    expect(boardLabel(sk, 19, previewView(sk, at(0)), at(0))).toBe('Line position after 10.Nxb5, Black to move.')
    expect(boardLabel(sk, 19, previewView(sk, at(1)), at(1))).toBe('Line position after 10...cxb5, White to move.')
  })

  it('says who is checkmated in a mating line and who is stalemated', () => {
    const fools = lineFromUcis('rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2', 4, ['d8h4'], 'line', '', sk)
    const preview: LinePreview = { line: fools, index: 0, target: 0 }
    expect(boardLabel(sk, 3, previewView(sk, preview), preview)).toBe('Line position after 2...Qh4#. White is checkmated.')
    const stale = lineFromUcis('k7/8/1K6/8/8/8/8/2Q5 w - - 0 1', 1, ['c1c7'], 'line', '', sk)
    expect(stale.steps[0].end).toBe('stalemate')
    const p2: LinePreview = { line: stale, index: 0, target: 0 }
    expect(boardLabel(sk, 3, previewView(sk, p2), p2)).toBe('Line position after 1.Qc7. Black is stalemated.')
  })
})
