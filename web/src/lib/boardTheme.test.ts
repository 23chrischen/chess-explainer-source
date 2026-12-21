import { describe, expect, it } from 'vitest'

import type { BoardMark, MoveReport } from '../types'
import { boardShapes, planShapes } from './boardTheme'

// The shapes only read uci, san, classification, fen_after and the marks.
function moveWith(shapes: BoardMark[], extra: Partial<MoveReport> = {}): MoveReport {
  return {
    uci: 'a1e1',
    san: 'Re1',
    classification: 'good',
    fen_after: '6k1/pp3ppp/8/8/8/8/PP3PPP/4R1K1 b - - 1 1',
    shapes,
    ...extra,
  } as MoveReport
}

const FILE: BoardMark = { kind: 'arrow', orig: 'e1', dest: 'e8', role: 'plan' }
const TARGET: BoardMark = { kind: 'circle', orig: 'f7', role: 'target' }
const OUTPOST: BoardMark = { kind: 'square', orig: 'd5', role: 'outpost' }

describe('planShapes', () => {
  it('draws arrows, circles and shaded squares in the plan brushes', () => {
    const shapes = planShapes([FILE, TARGET, OUTPOST])
    expect(shapes[0]).toEqual({ orig: 'e1', dest: 'e8', brush: 'plan' })
    expect(shapes[1]).toEqual({ orig: 'f7', brush: 'target' })
    expect(shapes[2].orig).toBe('d5')
    expect(shapes[2].below).toBe(true)
    expect(shapes[2].customSvg?.html).toContain('<rect')
  })

  it('leaves out an arrow the engine arrows already draw', () => {
    expect(planShapes([FILE], [{ orig: 'e1', dest: 'e8', brush: 'threat' }])).toEqual([])
  })

  it('is empty for a move without marks', () => {
    expect(planShapes(undefined)).toEqual([])
  })
})

describe('boardShapes with plan marks', () => {
  it('adds the marks only with plansOn', () => {
    const move = moveWith([FILE, TARGET])
    const off = boardShapes({ move, arrowsOn: true })
    const on = boardShapes({ move, arrowsOn: true, plansOn: true })
    expect(on.length - off.length).toBe(2)
    expect(on.some(s => s.brush === 'plan')).toBe(true)
  })

  it('circles the squares pointed at in the text, even with every toggle off', () => {
    const shapes = boardShapes({ move: moveWith([]), arrowsOn: false, squares: ['d5'] })
    expect(shapes).toContainEqual({ orig: 'd5', brush: 'target' })
  })
})
