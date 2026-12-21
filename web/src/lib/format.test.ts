import { describe, expect, it } from 'vitest'

import type { Classification, GameReport, MoveReport, MoveSkeleton } from '../types'
import {
  classLabel,
  classPlural,
  evalAfter,
  evalBarData,
  evalBefore,
  formatAccuracy,
  formatEta,
  formatEval,
  formatEvalShort,
  formatPgnDate,
  formatSwing,
  formatSwingShort,
  gameIdentity,
  humanTag,
  moveAccessibleName,
  moverWinChance,
  mistakeTallies,
  playerName,
  prettyEval,
  progressLabel,
  refWithSymbol,
  relativeDay,
  resultLabel,
  resultText,
  shortPlayerName,
  tallyText,
  winChanceText,
  winPercentAtPly,
} from './format'

const MINUS = '−'

function move(over: Partial<MoveReport> = {}): MoveReport {
  return {
    ply: 37,
    move_number: 19,
    color: 'white',
    san: 'Nxf6+',
    uci: 'd5f6',
    ref: '19.Nxf6+',
    fen_before: '',
    fen_after: '',
    classification: 'blunder',
    label: 'Blunder',
    symbol: '??',
    eval_before: '+4.83',
    eval_after: '-0.81',
    eval_after_cp: -81,
    eval_after_mate: null,
    eval_before_cp: 483,
    eval_before_mate: null,
    win_percent_before: 86,
    win_percent_after: 43,
    expected_loss: 0.4,
    accuracy: 10,
    best_move: 'Qe7',
    best_line: '',
    line: '',
    short: 'Takes the pawn, but the knight is lost.',
    long: '',
    tags: [],
    opening: '',
    best_line_uci: [],
    line_uci: [],
    ...over,
  }
}

describe('evals', () => {
  it('uses the true minus sign everywhere', () => {
    expect(formatEval(-81, null)).toBe(`${MINUS}0.81`)
    expect(formatEval(483, null)).toBe('+4.83')
    expect(formatEval(0, null)).toBe('0.00')
    expect(formatEval(null, 3)).toBe('#3')
    expect(formatEval(null, -2)).toBe(`#${MINUS}2`)
    expect(formatEval(null, 0)).toBe('#')
    expect(formatEval(null, null)).toBe('')
    expect(prettyEval('-0.40 #-2')).toBe(`${MINUS}0.40 #${MINUS}2`)
  })

  it('prefers the numbers over the engine strings, and falls back to them', () => {
    expect(evalAfter(move())).toBe(`${MINUS}0.81`)
    expect(evalBefore(move())).toBe('+4.83')
    const old = move({ eval_before_cp: undefined, eval_before_mate: undefined, eval_before: '-1.20', eval_after_cp: null })
    expect(evalBefore(old)).toBe(`${MINUS}1.20`)
    expect(evalAfter(old)).toBe(`${MINUS}0.81`) // eval_after is "-0.81"
  })

  it('writes the eval-bar figure without a sign: 0.8, 4.8, 12, #3', () => {
    expect(formatEvalShort(83, null)).toBe('0.8')
    expect(formatEvalShort(-83, null)).toBe('0.8')
    expect(formatEvalShort(483, null)).toBe('4.8')
    expect(formatEvalShort(1234, null)).toBe('12')
    expect(formatEvalShort(999, null)).toBe('10')
    expect(formatEvalShort(1000, null)).toBe('10')
    expect(formatEvalShort(null, 3)).toBe('#3')
    expect(formatEvalShort(null, -2)).toBe('#2')
    expect(formatEvalShort(null, 0)).toBe('#')
    expect(formatEvalShort(null, null)).toBe('')
  })

  it('writes the swing as "Eval a → b", or one value when it did not change', () => {
    expect(formatSwing(move())).toBe(`Eval +4.83 → ${MINUS}0.81`)
    expect(formatSwingShort(move())).toBe(`+4.83 → ${MINUS}0.81`)
    const same = move({ eval_before_cp: -65, eval_after_cp: -65 })
    expect(formatSwing(same)).toBe(`Eval ${MINUS}0.65`)
    expect(formatSwingShort(same)).toBe(`${MINUS}0.65`)
    const mate = move({ eval_before_cp: 300, eval_before_mate: null, eval_after_cp: null, eval_after_mate: -2 })
    expect(formatSwing(mate)).toBe(`Eval +3.00 → #${MINUS}2`)
  })

  it("reads White's winning chances at a ply", () => {
    const moves = [move({ win_percent_before: 52, win_percent_after: 55 }), move({ win_percent_after: 61 }), undefined]
    expect(winPercentAtPly(moves, 0)).toBe(52)
    expect(winPercentAtPly(moves, 2)).toBe(61)
    expect(winPercentAtPly(moves, 3)).toBeUndefined()
    expect(winPercentAtPly([move({ win_percent_before: undefined })], 0)).toBe(50)
    expect(winPercentAtPly([undefined], 0)).toBeUndefined()
  })
})

describe('win chance', () => {
  it("is the mover's: White's as stored, Black's as 100 minus it", () => {
    expect(moverWinChance(move(), null)).toEqual({ who: "White's", before: 86, after: 43 })
    const black = move({ color: 'black', win_percent_before: 14, win_percent_after: 57 })
    expect(moverWinChance(black, null)).toEqual({ who: "Black's", before: 86, after: 43 })
  })

  it('says "Your" when the reader is the side that moved, and not when they are the other side', () => {
    expect(moverWinChance(move(), 'white').who).toBe('Your')
    expect(moverWinChance(move(), 'black').who).toBe("White's")
    expect(moverWinChance(move({ color: 'black' }), 'black').who).toBe('Your')
  })

  it('has no "before" for an older report', () => {
    expect(moverWinChance(move({ win_percent_before: undefined }), null).before).toBeNull()
  })

  it('writes the band text, short for the eye and complete for the ear', () => {
    expect(winChanceText(move(), null)).toEqual({ visible: 'Win chance 86% → 43%', spoken: "White's win chance 86% to 43%" })
    expect(winChanceText(move(), 'white')).toEqual({ visible: 'Your win chance 86% → 43%', spoken: 'Your win chance 86% to 43%' })
    const unchanged = move({ win_percent_before: 44.2, win_percent_after: 43.9 })
    expect(winChanceText(unchanged, null)).toEqual({ visible: 'Win chance 44%', spoken: "White's win chance 44%" })
    expect(winChanceText(move({ win_percent_before: undefined }), null).visible).toBe('Win chance 43%')
  })
})

describe('progress', () => {
  const skeleton = Array.from({ length: 10 }, (_, i) => ({ ply: i + 1, move_number: Math.ceil((i + 1) / 2) }) as MoveSkeleton)

  it('counts full moves: the move being analysed of the last one', () => {
    expect(progressLabel(skeleton, 0)).toEqual({ n: 1, N: 5 })
    expect(progressLabel(skeleton, 5)).toEqual({ n: 3, N: 5 })
    expect(progressLabel(skeleton, 9)).toEqual({ n: 5, N: 5 })
    expect(progressLabel(skeleton, 10)).toEqual({ n: 5, N: 5 })
    expect(progressLabel([], 0)).toEqual({ n: 0, N: 0 })
  })

  it('rounds the time left to 5 s, then to whole minutes from 90 s', () => {
    expect(formatEta(0)).toBe('5 s')
    expect(formatEta(1_200)).toBe('5 s')
    expect(formatEta(12_400)).toBe('10 s')
    expect(formatEta(12_600)).toBe('15 s')
    expect(formatEta(42_000)).toBe('40 s')
    expect(formatEta(87_000)).toBe('85 s')
    expect(formatEta(89_900)).toBe('90 s')
    expect(formatEta(90_000)).toBe('2 min')
    expect(formatEta(149_000)).toBe('2 min')
    expect(formatEta(151_000)).toBe('3 min')
    expect(formatEta(-5)).toBe('5 s')
  })
})

describe('relativeDay', () => {
  const at = (y: number, m: number, d: number, h = 0, min = 0) => new Date(y, m - 1, d, h, min).getTime()
  const now = at(2025, 10, 4, 20, 5)

  it('says the time today, then Yesterday, then the date', () => {
    expect(relativeDay(at(2025, 10, 4, 18, 47), now)).toBe('Today, 18:47')
    expect(relativeDay(at(2025, 10, 4, 0, 3), now)).toBe('Today, 00:03')
    expect(relativeDay(at(2025, 10, 3, 23, 59), now)).toBe('Yesterday')
    expect(relativeDay(at(2025, 10, 2, 12), now)).toBe('2 Oct')
    expect(relativeDay(at(2025, 1, 15, 12), now)).toBe('15 Jan')
    expect(relativeDay(at(2024, 10, 2, 12), now)).toBe('2 Oct 2024')
  })

  it('counts calendar days, not 24-hour spans', () => {
    expect(relativeDay(at(2025, 10, 3, 0, 1), at(2025, 10, 4, 0, 0))).toBe('Yesterday')
    expect(relativeDay(at(2025, 12, 31, 23, 0), at(2026, 1, 1, 1, 0))).toBe('Yesterday')
    expect(relativeDay(at(2025, 12, 30, 23, 0), at(2026, 1, 1, 1, 0))).toBe('30 Dec 2025')
  })
})

describe('small text helpers', () => {
  it('humanises tags', () => {
    expect(humanTag('loses-material')).toBe('Loses material')
    expect(humanTag('fork')).toBe('Fork')
    expect(humanTag('hanging_piece')).toBe('Hanging piece')
    expect(humanTag('')).toBe('')
  })

  it('names the players, with White and Black for the unknown', () => {
    expect(playerName({ White: 'Paul Morphy', Black: '?' }, 'white')).toBe('Paul Morphy')
    expect(playerName({ White: 'Paul Morphy', Black: '?' }, 'black')).toBe('Black')
    expect(playerName({}, 'white')).toBe('White')
    expect(playerName({ White: ' ?? ' }, 'white')).toBe('White')
  })

  it('shortens a name for a subtitle', () => {
    expect(shortPlayerName('Paul Morphy')).toBe('Morphy')
    expect(shortPlayerName('Duke Karl / Count Isouard')).toBe('Duke Karl')
    expect(shortPlayerName('Robert James Fischer')).toBe('Fischer')
    expect(shortPlayerName('Anderssen')).toBe('Anderssen')
  })

  it('formats results and dates', () => {
    expect(resultText('1-0')).toBe('1–0')
    expect(resultText('0-1')).toBe('0–1')
    expect(resultText('1/2-1/2')).toBe('½–½')
    expect(resultText('*')).toBe('')
    expect(resultLabel('1/2-1/2')).toBe('½–½')
    expect(resultLabel('*')).toBe('Unfinished')
    expect(resultLabel(undefined)).toBe('Unfinished')
    expect(formatPgnDate('2023.01.05')).toBe('5 Jan 2023')
    expect(formatPgnDate('1858.??.??')).toBe('1858')
    expect(formatPgnDate('1858.06.??')).toBe('Jun 1858')
    expect(formatPgnDate('????.??.??')).toBe('')
  })

  it('writes accuracy with one decimal', () => {
    expect(formatAccuracy(74.26)).toBe('74.3')
    expect(formatAccuracy(100)).toBe('100.0')
    expect(formatAccuracy(null)).toBe('—')
  })
})

describe('gameIdentity', () => {
  it('writes the players and the meta line, dropping what is empty', () => {
    const headers = {
      White: '?',
      Black: '?',
      Result: '*',
      Event: 'My Games: 2/2/22',
      Date: '2023.01.05',
      Opening: 'Scandinavian Defense: Mieses-Kotroc Variation',
      ECO: 'B01',
    }
    expect(gameIdentity(headers)).toEqual({
      players: 'White vs Black',
      meta: 'Unfinished · Scandinavian Defense: Mieses-Kotroc Variation (B01) · My Games: 2/2/22 · 5 Jan 2023',
    })
  })

  it('prefers the report\'s opening and drops placeholders', () => {
    const headers = { White: 'Morphy', Black: 'Isouard', Result: '1-0', Event: '?', Date: '????.??.??' }
    expect(gameIdentity(headers, { opening: 'Philidor Defense', eco: 'C41' })).toEqual({
      players: 'Morphy vs Isouard',
      meta: '1–0 · Philidor Defense (C41)',
    })
    expect(gameIdentity(headers, { opening: null, eco: null }).meta).toBe('1–0')
    expect(gameIdentity(headers, { opening: '', eco: 'C41' }).meta).toBe('1–0 · C41')
  })
})

describe('moves and classes', () => {
  it('writes the ref with its symbol', () => {
    expect(refWithSymbol(move())).toBe('19.Nxf6+??')
    expect(refWithSymbol({ ref: '12...O-O' })).toBe('12...O-O')
  })

  it('names a move for a screen reader, analysed or not', () => {
    const skeleton = { ref: '24.Rxa8' } as MoveSkeleton
    expect(moveAccessibleName(skeleton, move())).toBe('19.Nxf6+, Blunder')
    expect(moveAccessibleName(skeleton, undefined)).toBe('24.Rxa8, not analysed yet')
    expect(moveAccessibleName(skeleton, undefined, true)).toBe('24.Rxa8, analysing now')
    expect(classLabel(move({ classification: 'great' }))).toBe('Great move')
  })

  it("keeps a newer report's own label for a class it does not know", () => {
    expect(classLabel(move({ classification: 'spectacular' as Classification, label: 'Spectacular' }))).toBe('Spectacular')
  })

  it('tallies the mistakes of both players for a recent game', () => {
    const counts = (over: Partial<Record<Classification, number>>) => ({ counts: over as Record<Classification, number> })
    const report = { white: counts({ blunder: 1, mistake: 2, best: 9 }), black: counts({ blunder: 1, inaccuracy: 3 }) } as unknown as GameReport
    expect(mistakeTallies(report)).toEqual([
      { cls: 'blunder', count: 2 },
      { cls: 'mistake', count: 2 },
      { cls: 'inaccuracy', count: 3 },
    ])
    const clean = { white: counts({ best: 9 }), black: counts({}) } as unknown as GameReport
    expect(mistakeTallies(clean)).toEqual([])
  })

  it('writes plurals and tallies for screen readers', () => {
    expect(classPlural('blunder')).toBe('blunders')
    expect(classPlural('miss')).toBe('misses')
    expect(classPlural('inaccuracy')).toBe('inaccuracies')
    expect(classPlural('best')).toBe('best moves')
    expect(tallyText('blunder', 2)).toBe('2 blunders')
    expect(tallyText('inaccuracy', 1)).toBe('1 inaccuracy')
    expect(tallyText('miss', 3)).toBe('3 misses')
  })
})

describe('evalBarData', () => {
  const moves = [
    move({ eval_before_cp: 20, eval_before_mate: null, win_percent_before: 52, eval_after_cp: 35, win_percent_after: 55 }),
    move({ ply: 2, eval_after_cp: -483, eval_after_mate: null, win_percent_after: 14 }),
    move({ ply: 3, eval_after_cp: null, eval_after_mate: 3, win_percent_after: 100 }),
    undefined,
  ]

  it('starts from the position before move 1', () => {
    expect(evalBarData(moves, 0)).toEqual({ whitePercent: 52, label: '0.2', leader: 'white' })
  })

  it('shows the evaluation after the shown move, and who leads', () => {
    expect(evalBarData(moves, 1)).toEqual({ whitePercent: 55, label: '0.4', leader: 'white' })
    expect(evalBarData(moves, 2)).toEqual({ whitePercent: 14, label: '4.8', leader: 'black' })
    expect(evalBarData(moves, 3)).toEqual({ whitePercent: 100, label: '#3', leader: 'white' })
  })

  it('is neutral for a move that is not analysed yet, or before the analysis starts', () => {
    expect(evalBarData(moves, 4).whitePercent).toBeNull()
    expect(evalBarData([], 0).whitePercent).toBeNull()
    expect(evalBarData([undefined, undefined], 0).whitePercent).toBeNull()
  })

  it('is neutral in a preview, except at checkmate where it fills for the winner', () => {
    expect(evalBarData(moves, 2, { turnColor: 'white' })).toEqual({ whitePercent: null, label: '', leader: 'white' })
    expect(evalBarData(moves, 2, { turnColor: 'black', end: 'stalemate' }).whitePercent).toBeNull()
    expect(evalBarData(moves, 2, { turnColor: 'black', end: 'checkmate' })).toEqual({ whitePercent: 100, label: '#', leader: 'white' })
    expect(evalBarData(moves, 2, { turnColor: 'white', end: 'checkmate' })).toEqual({ whitePercent: 0, label: '#', leader: 'black' })
  })
})
