import { describe, expect, it } from 'vitest'

import type { Better, MoveReport } from '../types'
import { applyAdvice } from './findable'
import { findChip, shownMove, withoutSlipSentence } from './findChip'

const grid = (p: number, rise = 0) =>
  Object.fromEntries([600, 800, 1000, 1100, 1200, 1500, 1800, 2100, 2200, 2600].map((l, i) => [String(l), Math.max(0, Math.min(1, p + rise * (i - 2)))]))

const option = (ref: string, value: number, p: Record<string, number>, engine = false) => ({
  uci: ref,
  ref,
  san: ref,
  score: `+${value}`,
  value,
  engine,
  p,
  steps: [],
  line_uci: [`${ref}-line`],
  line: `${ref} line`,
  text: `Better was ${ref}.`,
  simpler: '',
})

const better = (options = [option('6...Qg5', 0.41, grid(0.11, 0.05), true)]): Better => ({
  played_value: 0.24,
  level: 1000,
  style: 'easy',
  text: 'Better was 6...Qg5. It is hard to find: only 11% of players at your level would play it.',
  options,
  engine_hard: 'The engine’s top move is X, but only {pct} of {players} would find it.',
  hard: 'It is hard to find: only {pct} of {players} would play it.',
  players: 'players at your level',
})

const move = (extra: Partial<MoveReport> = {}) =>
  ({
    ply: 12,
    ref: '6...Qf6',
    color: 'black',
    classification: 'mistake',
    fen_before: 'fen',
    long: '6...Qf6 is a mistake. Better was 6...Qg5. It is hard to find: only 11% of players at your level would play it. The evaluation swings.',
    tags: ['findable'],
    played_probability: 0.095,
    better: better(),
    best_move: '6...Qg5',
    best_line_uci: ['6...Qg5-line'],
    side_lines: [],
    ...extra,
  }) as unknown as MoveReport

const settings = { rating: null, pool: 'other' as const, style: 'easy' as const }

describe('findChip', () => {
  it('names the better move and how many find it', () => {
    const chip = findChip(move(), settings, 'black')!
    expect([chip.label, chip.detail, chip.title]).toEqual(['Better 6...Qg5', 'found by 11%', '11% of players at your level find 6...Qg5.'])
    expect(chip.level).toBe(1000)
    expect(chip.curve.map(c => c.level)).toEqual([1000, 1500, 1800, 2100])
    expect(chip.engine).toBeNull()
  })

  it('calls a better move few find hard to find', () => {
    const m = move({ better: better([option('7...Ne7', 0.25, grid(0.06), true)]) })
    expect(findChip(m, settings, 'black')!.detail).toBe('hard to find, 6%')
  })

  it("names the engine's move in the panel when another move is suggested", () => {
    const m = move({ better: better([option('E', 0.5, grid(0.02), true), option('A', 0.45, grid(0.4))]) })
    const chip = findChip(m, settings, 'black')!
    expect(chip.label).toBe('Better A')
    expect(chip.engine).toEqual({ ref: 'E', p: 0.02 })
  })

  it('says a common slip is about the move played, before anything else', () => {
    const chip = findChip(move({ played_probability: 0.45 }), settings, 'black')!
    expect([chip.kind, chip.label, chip.detail, chip.title]).toEqual(['slip', 'Common slip', '45% play 6...Qf6', '45% of players at your level play 6...Qf6 here.'])
  })

  it('marks a hard find, without a share where the explanation gives none', () => {
    const found = { classification: 'best', better: null, played_probability: 0.04, tags: ['hard-find'] } as Partial<MoveReport>
    expect(findChip(move({ ...found, long: 'Only 4% of players at your level would find 6...Qf6.' }), settings, 'black')!.detail).toBe('found by 4%')
    expect(findChip(move({ ...found, long: 'Few players at your level would find 6...Qf6.' }), settings, 'black')!.detail).toBe('few find it')
  })

  it('has nothing to say about an ordinary move', () => {
    expect(findChip(move({ classification: 'good', better: null, played_probability: 0.5, tags: [] }), settings, 'black')).toBeNull()
  })
})

describe('the text beside the label', () => {
  it('leaves out the share sentences the label says', () => {
    expect(applyAdvice(move(), settings, 'black', false).long).toBe('6...Qf6 is a mistake. Better was 6...Qg5. The evaluation swings.')
    const hard = move({ better: { ...better([option('7...Ne7', 0.4, grid(0.06), true)]), text: 'Better was 6...Qg5. It is hard to find: only 11% of players at your level would play it.' } })
    // Without the label (the command line's text) the share stays in the sentence.
    expect(applyAdvice(hard, settings, 'black').long).toBe(
      '6...Qf6 is a mistake. Better was 7...Ne7. It is hard to find: only 6% of players at your level would play it. The evaluation swings.',
    )
    expect(applyAdvice(hard, settings, 'black', false).long).toBe('6...Qf6 is a mistake. Better was 7...Ne7. The evaluation swings.')
  })

  it('drops the common-slip sentence when the label says it', () => {
    const long = '9...d5 is an inaccuracy. The evaluation swings. 45% of players at your level would play 9...d5 here, so this is a common slip.'
    expect(withoutSlipSentence(long, '9...d5')).toBe('9...d5 is an inaccuracy. The evaluation swings.')
    expect(withoutSlipSentence(long, '9...Qf5')).toBe(long)
    const m = move({ ref: '9...d5', long, played_probability: 0.45, better: null })
    expect(shownMove(m, settings, 'black').long).toBe('9...d5 is an inaccuracy. The evaluation swings.')
  })
})
