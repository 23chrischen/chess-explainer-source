import { describe, expect, it } from 'vitest'

import { centeredScroll } from './useScrollEdges'

describe('centeredScroll', () => {
  // A 120px view over 20px rows: the row at 300 is centred at 300 - (120 - 20) / 2.
  it('centres an item in the view', () => {
    expect(centeredScroll(300, 20, 120, 0)).toBe(250)
    expect(centeredScroll(300, 20, 120, 0, true)).toBe(250)
  })

  it('never scrolls before the start', () => {
    expect(centeredScroll(10, 20, 120, 0)).toBe(0)
    expect(centeredScroll(0, 20, 120, 40)).toBe(0)
  })

  it('leaves the scroll alone for an item that is fully visible, when asked to', () => {
    expect(centeredScroll(300, 20, 120, 250, true)).toBe(250)
    expect(centeredScroll(250, 20, 120, 250, true)).toBe(250) // flush with the top edge
    expect(centeredScroll(350, 20, 120, 250, true)).toBe(250) // flush with the bottom edge
    expect(centeredScroll(300, 20, 120, 250)).toBe(250) // already centred: same answer
  })

  it('moves for an item that is cut off or out of view', () => {
    expect(centeredScroll(245, 20, 120, 250, true)).toBe(195) // half above the top edge
    expect(centeredScroll(360, 20, 120, 250, true)).toBe(310) // past the bottom edge
    expect(centeredScroll(1000, 20, 120, 0, true)).toBe(950)
  })
})
