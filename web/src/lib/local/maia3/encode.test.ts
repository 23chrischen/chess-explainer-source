// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest'

import shared from '../../../../../tests/data/maia3_encode_cases.json'
import { DIM, VOCAB_SIZE, encode, legalProbabilities, mirrorMove, moveIndex } from './encode'

// tests/data/maia3_encode_cases.json was made with the maia3 package itself (its tokenize_board,
// get_historical_tokens and move vocabulary): positions from a game, with short histories, promotions and castling.
describe('Maia-3 encoding', () => {
  it('has the package dimensions', () => {
    expect(DIM).toBe(shared.dim)
    expect(VOCAB_SIZE).toBe(4352)
  })

  for (const [n, c] of shared.cases.entries()) {
    it(`matches the package on case ${n} (${c.fens[c.fens.length - 1]})`, () => {
      const tokens = encode(c.fens)
      const ones = [...tokens.keys()].filter(i => tokens[i] !== 0)
      expect(ones).toEqual(c.ones)
      const black = c.fens[c.fens.length - 1].split(' ')[1] === 'b'
      expect(c.moves.map(m => moveIndex(black ? mirrorMove(m) : m))).toEqual(c.index)
    })
  }

  it('turns logits into probabilities over the legal moves', () => {
    const logits = new Float32Array(2 * VOCAB_SIZE)
    logits[moveIndex('e2e4')] = Math.log(3)
    logits[VOCAB_SIZE + moveIndex('e2e4')] = -100
    const p = legalProbabilities(logits, 2, ['e2e4', 'd2d4'], false)
    expect(p[0]).toEqual([0.75, 0.25])
    expect(p[1]).toEqual([0, 1])
    // Black to move: e7e5 is looked up as e2e4, the move seen from Black's side.
    expect(legalProbabilities(logits, 1, ['e7e5'], true)[0]).toEqual([1])
  })
})
