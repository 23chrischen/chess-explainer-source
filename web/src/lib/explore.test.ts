/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import type { GameReport } from '../types'
import { onePlyPgn, playOnBoard, stepRequest } from './explore'
import { lineFromUcis, lineLabel, lineLabelText } from './moveLinks'
import type { LinePreview } from './useReview'

const opera = JSON.parse(readFileSync(fileURLToPath(new URL('../../public/samples/opera.json', import.meta.url)), 'utf8')) as GameReport
const sk = opera.moves
const at = (line: LinePreview['line'], index: number): LinePreview => ({ line, index, target: index })
const label = (line: LinePreview['line']) => lineLabelText(lineLabel(line, false), ' · ')

describe('playOnBoard', () => {
  it("steps the game when the move is the game's own", () => {
    expect(playOnBoard(sk, 0, null, sk[0].uci)).toEqual({ kind: 'game', ply: 1 })
    expect(playOnBoard(sk, 5, null, sk[5].uci)).toEqual({ kind: 'game', ply: 6 })
  })

  it('starts the reader\'s line from the position shown', () => {
    expect(playOnBoard(sk, 1, null, 'g1f3').kind).toBe('illegal') // after 1.e4 it is Black's move
    const own = playOnBoard(sk, 1, null, 'c7c5')
    expect(own.kind).toBe('line')
    if (own.kind !== 'line') return
    expect(own.index).toBe(0)
    expect(own.line).toMatchObject({ startFen: sk[0].fen_after, startPly: 2, kind: 'explore', anchor: '1.e4', inGame: false })
    expect(own.line.steps.map(s => s.san)).toEqual(['c5'])
    expect(label(own.line)).toBe('Your line · after 1.e4')
  })

  it('reads "from the starting position" at ply 0', () => {
    const own = playOnBoard(sk, 0, null, 'd2d4')
    expect(own.kind === 'line' && label(own.line)).toBe('Your line · from the starting position')
  })

  it("follows a line's own next move and replaces the rest of it otherwise", () => {
    const own = playOnBoard(sk, 1, null, 'c7c5')
    if (own.kind !== 'line') throw new Error('expected a line')
    const longer = playOnBoard(sk, 1, at(own.line, 0), 'g1f3')
    if (longer.kind !== 'line') throw new Error('expected a line')
    expect(longer.line.steps.map(s => s.san)).toEqual(['c5', 'Nf3'])
    // Back to the start of the line, then the same first move: just steps.
    expect(playOnBoard(sk, 1, at(longer.line, -1), 'c7c5')).toEqual({ kind: 'line', line: longer.line, index: 0 })
    // A different second move replaces Nf3.
    const other = playOnBoard(sk, 1, at(longer.line, 0), 'b1c3')
    expect(other.kind === 'line' && other.line.steps.map(s => s.san)).toEqual(['c5', 'Nc3'])
  })

  it('turns an engine line the reader changes into their own line, labelled from the game', () => {
    const move = sk[18] // 10.Nxb5
    const better = lineFromUcis(move.fen_before, move.ply, ['c3b5', 'c6b5'], 'better', move.ref, sk)
    const changed = playOnBoard(sk, 19, at(better, 0), 'a7a6')
    expect(changed.kind).toBe('line')
    if (changed.kind !== 'line') return
    expect(changed.line).toMatchObject({ kind: 'explore', startFen: move.fen_before, startPly: move.ply, anchor: sk[17].ref })
    expect(changed.line.steps.map(s => s.uci)).toEqual(['c3b5', 'a7a6'])
  })

  it('keeps the label of a threat line, which does not start from the game', () => {
    const move = sk[18]
    const passed = move.fen_after.replace(' b ', ' w ')
    const threat = lineFromUcis(passed, move.ply + 2, ['h2h3'], 'threat', move.ref, sk)
    expect(threat.steps).toHaveLength(1)
    const changed = playOnBoard(sk, 19, at(threat, -1), 'a2a3')
    expect(changed.kind === 'line' && label(changed.line)).toBe(`Your line · what ${move.ref} threatens`)
  })
})

describe('explaining a move of the reader\'s line', () => {
  it('asks for a one-move game from the position before it', () => {
    expect(onePlyPgn('r2q1k1r/pp3p2/2pP2p1/7p/2p2Q2/2P5/P4PPP/3RR1K1 w - - 0 21', 'Re7')).toBe(
      '[SetUp "1"]\n[FEN "r2q1k1r/pp3p2/2pP2p1/7p/2p2Q2/2P5/P4PPP/3RR1K1 w - - 0 21"]\n\n21. Re7 *\n',
    )
    expect(onePlyPgn(sk[0].fen_after, 'c5')).toContain('\n\n1... c5 *')
  })

  it('names each step by its place in the game', () => {
    const own = playOnBoard(sk, 1, null, 'c7c5')
    if (own.kind !== 'line') throw new Error('expected a line')
    const longer = playOnBoard(sk, 1, at(own.line, 0), 'g1f3')
    if (longer.kind !== 'line') throw new Error('expected a line')
    expect(stepRequest(longer.line, 0)).toMatchObject({ fenBefore: sk[0].fen_after, san: 'c5', ply: 2, ref: '1...c5' })
    expect(stepRequest(longer.line, 1)).toMatchObject({ fenBefore: longer.line.steps[0].fen, san: 'Nf3', ply: 3, ref: '2.Nf3' })
    expect(stepRequest(longer.line, 2)).toBeNull()
  })
})
