/// <reference types="node" />
import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { Chess } from 'chessops/chess'
import { makeFen } from 'chessops/fen'
import { makeSan } from 'chessops/san'
import { parseUci } from 'chessops/util'
import { describe, expect, it } from 'vitest'

import type { GameReport, MoveSkeleton } from '../types'
import { passTurn, replayLine } from './chess'
import {
  gameMoveLine,
  gamePlyOfStep,
  gamePrefixLength,
  lineFromUcis,
  lineLabel,
  lineLabelText,
  lineNotation,
  linkify,
  playSans,
  refAt,
  type LinkContext,
  type LineKind,
  type ResolvedLine,
} from './moveLinks'

const SAMPLES = ['opera', 'immortal', 'evergreen', 'century']
const USER_GAME = '/tmp/claude-0/-home-user-chess-explainer/c0813104-f5a3-51c0-ad21-2552aa996233/scratchpad/samples/user_game.json'

function readReport(path: string): GameReport {
  return JSON.parse(readFileSync(path, 'utf8')) as GameReport
}

const reports: { name: string; report: GameReport }[] = SAMPLES.map(name => ({
  name,
  report: readReport(fileURLToPath(new URL(`../../public/samples/${name}.json`, import.meta.url))),
}))
if (existsSync(USER_GAME)) reports.push({ name: 'user_game', report: readReport(USER_GAME) })

/** A game as the viewer knows it before analysis, from UCI moves. */
function skeletonFrom(ucis: string[]): MoveSkeleton[] {
  const pos = Chess.default()
  return ucis.map((uci, i) => {
    const move = parseUci(uci)!
    const san = makeSan(pos, move)
    const fen_before = makeFen(pos.toSetup())
    pos.play(move)
    return {
      ply: i + 1,
      move_number: Math.ceil((i + 1) / 2),
      color: i % 2 ? 'black' : 'white',
      san,
      uci,
      ref: refAt(i + 1, san),
      fen_before,
      fen_after: makeFen(pos.toSetup()),
    }
  })
}

// Scholar's mate: 1.e4 e5 2.Qh5 Nc6 3.Bc4 Nf6 4.Qxf7#
const SCHOLAR = ['e2e4', 'e7e5', 'd1h5', 'b8c6', 'f1c4', 'g8f6', 'h5f7']
const game = skeletonFrom(SCHOLAR)

describe('references in the sample reports', () => {
  const texts = (report: GameReport) => [
    ...report.moves.flatMap(m => [
      { text: m.short, ctx: { skeleton: report.moves, current: m, previous: report.moves[m.ply - 2] } },
      { text: m.long, ctx: { skeleton: report.moves, current: m, previous: report.moves[m.ply - 2] } },
    ]),
    { text: report.summary, ctx: { skeleton: report.moves } as LinkContext },
  ]

  it('resolves at least 99% of the runs of moves, across all the reports', () => {
    let runs = 0
    let resolved = 0
    const unresolved: string[] = []
    for (const { name, report } of reports) {
      for (const { text, ctx } of texts(report)) {
        for (const seg of linkify(text, ctx)) {
          if (seg.kind !== 'moves') continue
          runs++
          if (seg.line && seg.line.steps.length === seg.tokens.length) resolved++
          else unresolved.push(`${name}: ${seg.tokens.map(t => t.text).join(' ')}`)
        }
      }
    }
    expect(runs).toBeGreaterThan(600)
    expect(resolved / runs, unresolved.join('\n')).toBeGreaterThanOrEqual(0.99)
  })

  it('replays every resolved line legally, written exactly as the text writes it', () => {
    for (const { report } of reports) {
      for (const { text, ctx } of texts(report)) {
        for (const seg of linkify(text, ctx)) {
          if (seg.kind !== 'moves' || !seg.line) continue
          const { line } = seg
          const replay = replayLine(line.startFen, line.steps.map(s => s.uci))
          expect(replay.map(s => s.fen)).toEqual(line.steps.map(s => s.fen))
          // A bare reply ("Nf6" after "3.Bc4") has no number to compare, so compare the move itself.
          expect(line.steps.map(s => s.san)).toEqual(seg.tokens.map(t => t.san))
          expect(line.steps.length).toBeLessThanOrEqual(seg.tokens.length)
        }
      }
    }
  })

  it('marks a line as in the game only when every move is the one played', () => {
    for (const { report } of reports) {
      for (const { text, ctx } of texts(report)) {
        for (const seg of linkify(text, ctx)) {
          if (seg.kind !== 'moves' || !seg.line) continue
          const { line } = seg
          const played = line.steps.every((s, i) => ctx.skeleton[line.startPly - 1 + i]?.uci === s.uci)
          expect(line.inGame).toBe(played && ctx.skeleton[line.startPly - 1]?.fen_before === line.startFen)
          expect(line.kind === 'game').toBe(line.inGame)
        }
      }
    }
  })

  it('treats the explained move naming itself as a self reference, not a link', () => {
    const { report } = reports[0]
    const move = report.moves.find(m => m.long.startsWith(m.ref))!
    const segments = linkify(move.long, { skeleton: report.moves, current: move, previous: report.moves[move.ply - 2] })
    const first = segments.find(s => s.kind === 'moves')!
    expect(first.kind === 'moves' && first.self).toBe(true)
    // The same text read for another move is a plain link.
    const other = report.moves[move.ply]
    const elsewhere = linkify(move.long, { skeleton: report.moves, current: other, previous: move })
    const link = elsewhere.find(s => s.kind === 'moves')!
    expect(link.kind === 'moves' && link.self).toBe(false)
  })

  it('leaves references that match no position as text', () => {
    const segments = linkify('Then 25.Qxz9 would win.', { skeleton: game })
    expect(segments.every(s => s.kind === 'text')).toBe(true)
    const unreal = linkify('Black plays 40.Qh5 here.', { skeleton: game })
    expect(unreal.some(s => s.kind === 'moves' && s.line === null)).toBe(true)
  })
})

describe('anchors of lines in the game', () => {
  it('drops the ? or ! the text carries, so labels read "from 4.Qxf7#"', () => {
    const run = linkify('After 4.Qxf7#!! the game ends.', { skeleton: game }).find(s => s.kind === 'moves')!
    if (run.kind !== 'moves' || !run.line) throw new Error('not resolved')
    expect(run.tokens[0].text).toBe('4.Qxf7#!!') // the token keeps what was written
    expect(run.line.kind).toBe('game')
    expect(run.line.anchor).toBe('4.Qxf7#')
    expect(lineLabel(run.line, false)).toEqual({ title: 'Game', lead: 'from', anchor: '4.Qxf7#', tail: '' })
  })

  it('does not link a move written without the mate sign it needs', () => {
    const run = linkify('After 4.Qxf7?! the game ends.', { skeleton: game }).find(s => s.kind === 'moves')!
    expect(run.kind === 'moves' && run.line).toBeNull()
  })
})

function line(kind: LineKind, anchor: string, startPly = 20): ResolvedLine {
  return { startFen: '', startPly, steps: [], inGame: false, kind, anchor }
}

describe('lineLabel', () => {
  it('writes each kind the way §5.5 does', () => {
    expect(lineLabel(line('better', '19.Nxf6+'), true)).toEqual({ title: 'Better line', lead: 'instead of', anchor: '19.Nxf6+', tail: '' })
    expect(lineLabel(line('alternative', '19.Nxf6+'), false)).toEqual({ title: 'Alternative', lead: 'instead of', anchor: '19.Nxf6+', tail: '' })
    expect(lineLabel(line('reply', '19.Nxf6+'), true)).toEqual({ title: 'Punished by', lead: 'after', anchor: '19.Nxf6+', tail: '' })
    expect(lineLabel(line('reply', '20.Ng5'), false)).toEqual({ title: 'Expected', lead: 'after', anchor: '20.Ng5', tail: '' })
    expect(lineLabel(line('threat', '20.Ng5'), false)).toEqual({ title: 'Threat', lead: 'what', anchor: '20.Ng5', tail: 'threatens' })
    expect(lineLabel(line('faced-threat', '19...Qxf6'), false)).toEqual({ title: 'Threat', lead: 'what', anchor: '19...Qxf6', tail: 'threatened' })
    expect(lineLabel(line('faced-threat', ''), false)).toEqual({ title: 'Threat', lead: 'that had to be met', anchor: '', tail: '' })
    expect(lineLabel(line('line', '20.Ng5'), false)).toEqual({ title: 'Line', lead: 'after', anchor: '20.Ng5', tail: '' })
    expect(lineLabel(line('line', '', 1), false)).toEqual({ title: 'Line', lead: 'from the starting position', anchor: '', tail: '' })
    expect(lineLabel(line('game', '19.Nxf6+'), false)).toEqual({ title: 'Game', lead: 'from', anchor: '19.Nxf6+', tail: '' })
  })

  it('reads as one string for screen readers', () => {
    expect(lineLabelText(lineLabel(line('reply', '19.Nxf6+'), true))).toBe('Punished by, after 19.Nxf6+')
    expect(lineLabelText(lineLabel(line('threat', '20.Ng5'), false))).toBe('Threat, what 20.Ng5 threatens')
    expect(lineLabelText(lineLabel(line('line', '', 1), false), ' · ')).toBe('Line · from the starting position')
  })

  it('labels the runs the resolver finds in a real report', () => {
    const { report } = reports[0]
    const labels = new Set<string>()
    for (const move of report.moves) {
      const ctx = { skeleton: report.moves, current: move, previous: report.moves[move.ply - 2] }
      for (const seg of linkify(move.long, ctx)) {
        if (seg.kind === 'moves' && seg.line) {
          const label = lineLabel(seg.line, ['inaccuracy', 'mistake', 'miss', 'blunder'].includes(move.classification))
          expect(label.title).not.toBe('')
          expect(label.lead).not.toBe('')
          labels.add(label.title)
        }
      }
    }
    expect(labels.size).toBeGreaterThanOrEqual(3)
  })
})

describe('gameMoveLine and gamePlyOfStep', () => {
  it('plays a game move from the position before it', () => {
    const qh5 = gameMoveLine(game, 3)!
    expect(qh5.startFen).toBe(game[2].fen_before)
    expect(qh5.steps.map(s => s.san)).toEqual(['Qh5'])
    expect(qh5.kind).toBe('game')
    expect(qh5.anchor).toBe(game[2].ref)
    expect(gamePlyOfStep(qh5, 0, game)).toBe(3)
    expect(gameMoveLine(game, 99)).toBeNull()
  })

  it('names a ply only for the game moves of a line, not its start or what leaves the game', () => {
    const diverge = lineFromUcis(game[4].fen_before, 5, ['f1c4', 'g8f6', 'c4f7'], 'line', '', game)
    expect(gamePlyOfStep(diverge, -1, game)).toBeNull()
    expect(gamePlyOfStep(diverge, 0, game)).toBe(5)
    expect(gamePlyOfStep(diverge, 1, game)).toBe(6)
    expect(gamePlyOfStep(diverge, 2, game)).toBeNull()
  })
})

describe('gamePrefixLength', () => {
  const fromGame = (k: number, ucis: string[], ply = k + 1) =>
    lineFromUcis(game[k].fen_before, ply, ucis, 'line', '', game)

  it('counts every move of a line that is the game itself', () => {
    const whole = fromGame(0, SCHOLAR)
    expect(whole.inGame).toBe(true)
    expect(gamePrefixLength(whole, game)).toBe(7)
  })

  it('stops where the line leaves the game', () => {
    const diverge = fromGame(4, ['f1c4', 'g8f6', 'c4f7']) // 3.Bc4 Nf6 4.Bxf7+ instead of 4.Qxf7#
    expect(diverge.steps).toHaveLength(3)
    expect(diverge.inGame).toBe(false)
    expect(gamePrefixLength(diverge, game)).toBe(2)
  })

  it('previews what lies past the end of the game (28.Kh1 after the played 27...Qxf2+)', () => {
    const short = game.slice(0, 5) // the game as far as 3.Bc4
    const past = fromGame(0, ['e2e4', 'e7e5', 'd1h5', 'b8c6', 'f1c4', 'g8f6', 'h5f7'])
    expect(gamePrefixLength(past, short)).toBe(5)
    expect(past.inGame).toBe(true)
  })

  it('is 0 unless the line starts from the game position', () => {
    // What 2.Qh5 threatens if Black passes: the queen takes f7. It starts from another position.
    const wrongStart = lineFromUcis(passTurn(game[2].fen_after), 5, ['h5f7'], 'threat', '', game)
    expect(wrongStart.steps).toHaveLength(1)
    expect(gamePrefixLength(wrongStart, game)).toBe(0)
    expect(gamePrefixLength({ ...fromGame(2, ['d1h5']), startPly: 99 }, game)).toBe(0)
    expect(gamePrefixLength({ ...fromGame(2, ['d1h5']), startPly: 4 }, game)).toBe(0) // right moves, wrong ply
  })

  it('is 0 for a line with no steps', () => {
    expect(gamePrefixLength(line('line', ''), game)).toBe(0)
  })
})

describe('lineFromUcis on the reports\' engine lines (the lines table)', () => {
  it('replays every better line, reply and threat completely, from where the table says', () => {
    let lines = 0
    for (const { name, report } of reports) {
      for (const m of report.moves) {
        const rows: [string, string[], string, number, LineKind][] = [
          ['better', m.best_line_uci, m.fen_before, m.ply, 'better'],
          ['reply', m.line_uci, m.fen_after, m.ply + 1, 'reply'],
          ['threat', m.threat_uci ?? [], passTurn(m.fen_after), m.ply + 2, 'threat'],
        ]
        for (const [what, ucis, fen, startPly, kind] of rows) {
          if (!ucis.length) continue
          lines++
          const l = lineFromUcis(fen, startPly, ucis, kind, m.ref, report.moves)
          expect(l.steps.length, `${name} ${m.ref} ${what}`).toBe(ucis.length)
          expect(lineLabel(l, true).anchor).toBe(m.ref)
        }
      }
    }
    expect(lines).toBeGreaterThan(300)
  })
})

describe('lineFromUcis', () => {
  it('replays the engine moves and keeps the kind and anchor it is given', () => {
    const l = lineFromUcis(game[4].fen_before, 5, ['f1c4', 'g8f6', 'h5f7'], 'better', '3.Bc4', game)
    expect(l.kind).toBe('better')
    expect(l.anchor).toBe('3.Bc4')
    expect(l.startPly).toBe(5)
    expect(l.steps.map(s => s.san)).toEqual(['Bc4', 'Nf6', 'Qxf7#'])
    expect(l.steps[2].end).toBe('checkmate')
    expect(l.inGame).toBe(true)
  })

  it('stops at the first illegal move', () => {
    const l = lineFromUcis(game[0].fen_before, 1, ['e2e4', 'e2e4', 'e7e5'], 'line', '', game)
    expect(l.steps).toHaveLength(1)
  })

  it('is not in the game when nothing could be played', () => {
    expect(lineFromUcis(game[0].fen_before, 1, ['e2e5'], 'line', '', game).inGame).toBe(false)
  })
})

describe('lineNotation', () => {
  it('numbers the first move and White moves, and leaves Black replies bare', () => {
    const l = lineFromUcis(game[3].fen_before, 4, ['b8c6', 'f1c4', 'g8f6', 'h5f7'], 'line', '', game)
    expect(lineNotation(l.startPly, l.steps)).toEqual(['2...Nc6', '3.Bc4', 'Nf6', '4.Qxf7#'])
    const white = lineFromUcis(game[4].fen_before, 5, ['f1c4', 'g8f6'], 'line', '', game)
    expect(lineNotation(white.startPly, white.steps)).toEqual(['3.Bc4', 'Nf6'])
  })
})

describe('playSans', () => {
  it('writes castling as the king\'s two-square move', () => {
    const fen = 'r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1'
    expect(playSans(fen, ['O-O', 'O-O-O'])?.map(s => s.uci)).toEqual(['e1g1', 'e8c8'])
  })

  it('does not mistake a rook move from e1/e8 for castling', () => {
    // Re8xa8: chessops writes it e8a8, which is also king-takes-rook notation.
    const fen = 'r3Rrk1/p1pn2qp/1p4p1/8/8/4Q3/PPP2PPP/R5K1 w - - 4 24'
    const steps = playSans(fen, ['Rxa8'])
    expect(steps?.map(s => s.uci)).toEqual(['e8a8'])
    expect(replayLine(fen, ['e8a8'])[0].fen).toBe(steps?.[0].fen)
  })

  it('rejects a move written differently from how notation writes it', () => {
    expect(playSans(game[0].fen_before, ['e4+'])).toBeNull()
    expect(playSans(game[0].fen_before, ['Ke2'])).toBeNull()
  })
})

describe('side lines quoted in the text', () => {
  it('links a line that starts from its own position', () => {
    const { report } = reports[0]
    const current = report.moves[10]
    const side = { fen: current.fen_after, ply: current.ply + 1, uci: current.line_uci.slice(0, 2) }
    const withSide = { ...current, line_uci: [], best_line_uci: [], side_lines: [side] }
    const sans = replayLine(side.fen, side.uci).map(s => s.san)
    const text = `${refAt(side.ply, sans[0])} ${sans[1]}`
    const segments = linkify(text, { skeleton: report.moves, current: withSide })
    expect(segments.some(s => s.kind === 'moves' && s.line !== null)).toBe(true)
  })

  it('links the line people would play, quoted by the human-model note', () => {
    const { report } = reports[0]
    const current = report.moves[10]
    const human = current.line_uci.slice(0, 2)
    const withHuman = { ...current, line_uci: [], best_line_uci: [], side_lines: [], human_line_uci: human }
    const sans = replayLine(current.fen_after, human).map(s => s.san)
    const text = `Around 1500, 60% of players would play ${refAt(current.ply + 2, sans[1])}.`
    const segments = linkify(text, { skeleton: report.moves, current: withHuman })
    expect(segments.some(s => s.kind === 'moves' && s.line !== null)).toBe(true)
  })
})
