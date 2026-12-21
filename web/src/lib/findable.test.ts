import { describe, expect, it } from 'vitest'

import shared from '../../../tests/data/findable_cases.json'
import type { Better, MoveReport } from '../types'
import { PLACEHOLDER, STYLE_OPTIONS, adviceFor, adviceLevel, advicePlayers, applyAdvice, compose, findability, percent, pick } from './findable'

describe('compose', () => {
  it('agrees with the Python composer on every shared case', () => {
    for (const c of shared.cases) {
      expect(compose(c.better as unknown as Better, c.level, c.style as Better['style']), c.name).toBe(c.text)
    }
  })

  it('never leaves a template slot such as {players} in the text', () => {
    for (const c of shared.cases) {
      for (const level of [600, 1100, 1500, 1900, 2600]) {
        for (const { value: style } of STYLE_OPTIONS) {
          for (const players of [undefined, 'players at your level']) {
            const text = compose(c.better as unknown as Better, level, style, players)
            expect(text, `${c.name} ${level} ${style}`).not.toMatch(PLACEHOLDER)
          }
        }
      }
    }
  })
})

const option = (ref: string, value: number, p: number, engine = false, steps: [string, number][] = []) => ({
  uci: ref,
  ref,
  san: ref,
  score: `+${value}`,
  value,
  engine,
  p: { '1100': p / 2, '1500': p, '1900': p },
  steps: steps.map(([s, q]) => ({ ref: s, after: 'x', uci: s, p: { '1100': q, '1500': q, '1900': q }, text: `Then ${s} ({pct}).` })),
  line_uci: [`${ref}-line`],
  line: `${ref} line`,
  text: `Better was ${ref}.`,
  simpler: `Or ${ref}.`,
})

const better = (): Better => ({
  played_value: 0.3,
  level: 1500,
  style: 'balanced',
  text: 'Better was E.',
  options: [option('E', 0.6, 0.15, true), option('A', 0.58, 0.6)],
  engine_hard: 'The engine’s top move is E, but only {pct} of players around {level} would find it.',
  hard: 'It is hard to find: only {pct} of players around {level} would play it.',
})

const move = (color: 'white' | 'black' = 'white') =>
  ({
    ply: 5,
    color,
    fen_before: 'fen',
    long: 'Nf3 is a mistake. Better was E. The evaluation swings.',
    better: better(),
    best_move: 'E',
    best_line_uci: ['E-line'],
    side_lines: [],
  }) as unknown as MoveReport

describe('the ladder', () => {
  it('uses the hardest step of the plan', () => {
    expect(findability(option('E', 0.7, 0.45, true, [['S', 0.08]]), 1500)).toEqual([0.08, 0])
  })

  it('keeps the engine move when it is findable, else takes an easier one', () => {
    const [e, a] = better().options
    expect(pick([e, a], 0.3, 1500, 'balanced')[0].ref).toBe('E')
    expect(pick([e, a], 0.3, 1100, 'balanced')[0].ref).toBe('A') // 7.5% at 1100
  })

  it('writes percentages as the server does', () => {
    expect([percent(0.004), percent(0.125), percent(0.135), percent(0.999)]).toEqual(['<1%', '12%', '14%', '>99%'])
  })
})

describe('applyAdvice', () => {
  it('leaves the move alone when nothing changes', () => {
    const m = move()
    expect(applyAdvice(m, { rating: null, pool: 'other', style: 'balanced' }, null)).toBe(m)
  })

  it("follows the reader's rating for their own moves only", () => {
    const settings = { rating: 1000, pool: 'lichess_blitz' as const, style: 'balanced' as const }
    expect(adviceLevel(move('white'), settings, 'white')).toBe(1100)
    expect(adviceLevel(move('black'), settings, 'white')).toBe(1500)
    const shown = applyAdvice(move('white'), settings, 'white')
    expect(shown.long).toBe(
      'Nf3 is a mistake. Better was A. The engine’s top move is E, but only 8% of players around 1100 would find it. The evaluation swings.',
    )
    expect(shown.best_move).toBe('A')
    expect(shown.best_line_uci).toEqual(['A-line'])
    expect(shown.better_eval).toBe('+0.58')
    expect(shown.side_lines).toEqual([{ fen: 'fen', ply: 5, uci: ['E-line'] }])
  })

  it('names whose level the advice is for rather than a number on the model’s scale', () => {
    const settings = { rating: 1100, pool: 'chesscom_rapid' as const, style: 'balanced' as const }
    expect(advicePlayers(move('white'), settings, 'white')).toBe('players at your level')
    const m = move('black')
    m.better = { ...better(), players: 'players at your opponent’s level' }
    expect(advicePlayers(m, settings, 'white')).toBe('players at your opponent’s level')
    expect(advicePlayers(move('black'), settings, 'white')).toBeUndefined() // an older report: the band is named
    const b = { ...better(), engine_hard: 'The engine’s top move is E, but only {pct} of {players} would find it.' }
    expect(compose(b, 1100, 'balanced', 'players at your level')).toBe(
      'Better was A. The engine’s top move is E, but only 8% of players at your level would find it.',
    )
    expect(compose(b, 1100, 'balanced')).toBe('Better was A. The engine’s top move is E, but only 8% of players around 1100 would find it.')
  })

  it('keeps the server’s sentence when a template has a slot this page cannot fill', () => {
    const m = move('white')
    m.better = { ...better(), engine_hard: 'The engine’s top move is E, but only {pct} of {readers} would find it.' }
    expect(applyAdvice(m, { rating: 1000, pool: 'lichess_blitz', style: 'balanced' }, 'white')).toBe(m)
  })

  it("shows the engine's move for the engine style", () => {
    const m = move()
    m.long = m.long.replace('Better was E.', 'Better was A. The engine’s top move is E, but only 2% of players around 1500 would find it.')
    m.better!.text = 'Better was A. The engine’s top move is E, but only 2% of players around 1500 would find it.'
    const shown = applyAdvice(m, { rating: null, pool: 'other', style: 'engine' }, null)
    expect(shown.long).toBe('Nf3 is a mistake. Better was E. The evaluation swings.')
  })
})

describe('adviceFor', () => {
  const ratings = {
    white: { rating: 800, pool: 'chesscom_rapid', model: 1060, source: 'request' as const, level: 1100 },
    black: { rating: 1450, pool: 'lichess_rapid', model: 1300, source: 'pgn' as const, level: 1300 },
  }

  it('names the rating the reader typed, not its value on the model’s scale', () => {
    const settings = { rating: 800, pool: 'chesscom_rapid' as const, style: 'balanced' as const }
    const { label, detail } = adviceFor(move('white'), settings, 'white')
    expect(label).toBe('your rating (800 chess.com rapid)')
    expect(detail).toMatch(/^About \d+ on Lichess blitz/)
  })

  it('names the opponent’s rating from the report, and a band only when no rating is known', () => {
    const settings = { rating: 800, pool: 'chesscom_rapid' as const, style: 'balanced' as const }
    expect(adviceFor(move('black'), settings, 'white', ratings).label).toBe('your opponent’s rating (1450 Lichess rapid)')
    expect(adviceFor(move('black'), { ...settings, rating: null }, null, ratings).label).toBe('Black’s rating (1450 Lichess rapid)')
    expect(adviceFor(move('black'), settings, 'white').label).toBe('players around 1500')
    const unknown = { ...ratings, black: { ...ratings.black, rating: null, source: 'default' as const } }
    expect(adviceFor(move('black'), settings, 'white', unknown).label).toBe('players around 1500')
  })

  it('says when a rating is outside what the model knows', () => {
    const settings = { rating: 400, pool: 'lichess_blitz' as const, style: 'balanced' as const }
    const { label, detail } = adviceFor(move('white'), settings, 'white')
    expect(label).toBe('your rating (400 Lichess blitz)')
    expect(detail).toBe('modelled at 1100, the lowest level the model knows')
  })
})
