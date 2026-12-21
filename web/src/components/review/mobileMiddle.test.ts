import { describe, expect, it } from 'vitest'

import type { NextAction } from '../../lib/navigation'
import { mobileMiddle } from './mobileMiddle'

const mistake: NextAction = {
  kind: 'mistake',
  label: 'Next mistake · 21.Nxf7?',
  target: { ply: 41, ref: '21.Nxf7', refSymbol: '21.Nxf7?' },
}
const keyMoment: NextAction = {
  kind: 'keyMoment',
  label: 'Next key moment · 12.Nd5!',
  target: { ply: 23, ref: '12.Nd5', refSymbol: '12.Nd5!' },
}
const overview: NextAction = { kind: 'overview', label: 'Back to overview' }
const base = { startTarget: { label: '10...f6?' }, returnTo: null, next: mistake }

describe('mobileMiddle (§7.15)', () => {
  it('a preview offers Back to game as the primary, whatever else is going on', () => {
    expect(mobileMiddle({ ...base, mode: 'preview' })).toEqual({ label: 'Back to game', kind: 'primary', action: 'back-to-game' })
  })

  it('ply 0 offers to start the review at the first key moment', () => {
    expect(mobileMiddle({ ...base, mode: 'overview' })).toEqual({
      label: 'Start the review · 10...f6?',
      kind: 'primary',
      action: 'start-review',
    })
  })

  it('without a target the overview still offers to start', () => {
    expect(mobileMiddle({ ...base, mode: 'overview', startTarget: null }).label).toBe('Start the review')
  })

  it('an overview opened over a move goes back to that move', () => {
    expect(mobileMiddle({ ...base, mode: 'overview', returnTo: { label: '19.Nxf6+??' } })).toEqual({
      label: 'Back to 19.Nxf6+??',
      kind: 'primary',
      action: 'back-to-move',
    })
  })

  it('in the game, a later error gives the secondary Next mistake, named by its plain reference', () => {
    expect(mobileMiddle({ ...base, mode: 'game' })).toEqual({
      label: 'Next mistake · 21.Nxf7',
      kind: 'secondary',
      action: 'next-mistake',
    })
  })

  it('with no later error it goes back to the overview', () => {
    expect(mobileMiddle({ ...base, mode: 'game', next: overview })).toEqual({
      label: 'Back to overview',
      kind: 'secondary',
      action: 'overview',
    })
  })

  it('a game without errors offers the next key moment', () => {
    expect(mobileMiddle({ ...base, mode: 'game', next: keyMoment })).toEqual({
      label: 'Next key moment · 12.Nd5',
      kind: 'secondary',
      action: 'next-key-moment',
    })
  })
})
