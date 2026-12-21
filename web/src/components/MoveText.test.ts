import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { Chess } from 'chessops/chess'
import { makeFen } from 'chessops/fen'
import { makeSan } from 'chessops/san'
import { parseUci } from 'chessops/util'
import { describe, expect, it } from 'vitest'

import type { MoveSkeleton } from '../types'
import { linkify, refAt, type LinkContext } from '../lib/moveLinks'
import { MoveText, type MoveTextProps } from './MoveText'

// Scholar's mate: 1.e4 e5 2.Qh5 Nc6 3.Bc4 Nf6 4.Qxf7#
function game(): MoveSkeleton[] {
  const pos = Chess.default()
  return ['e2e4', 'e7e5', 'd1h5', 'b8c6', 'f1c4', 'g8f6', 'h5f7'].map((uci, i) => {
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

const skeleton = game()
const context: LinkContext = { skeleton }
const noop = () => {}

function render(props: Partial<MoveTextProps> & { text: string }): string {
  return renderToStaticMarkup(createElement(MoveText, { context, onPlayLine: noop, ...props }))
}

describe('MoveText markup (§5.1)', () => {
  it('underlines the spaces of a run and glues the punctuation to its last move', () => {
    const html = render({ text: 'Then 3.Bc4 Nf6 4.Qxf7#.' })
    expect(html).toBe(
      'Then ' +
        '<span class="mv-run">' +
        '<button type="button" class="mv" aria-label="Show 3.Bc4 on the board">3.Bc4</button> ' +
        '<button type="button" class="mv" aria-label="Show 3...Nf6 on the board">Nf6</button> ' +
        '</span>' +
        '<span class="whitespace-nowrap">' +
        '<button type="button" class="mv" aria-label="Show 4.Qxf7# on the board">4.Qxf7#</button>.</span>',
    )
  })

  it('has no run wrapper for a single move', () => {
    const html = render({ text: 'Try 3.Bc4, then wait.' })
    expect(html).not.toContain('mv-run')
    expect(html).toContain('<span class="whitespace-nowrap"><button type="button" class="mv" aria-label="Show 3.Bc4 on the board">3.Bc4</button>,</span> then wait.')
  })

  it('marks the previewed move as current and the moves before it as the trail', () => {
    const [run] = linkify('Then 3.Bc4 Nf6 4.Qxf7#.', context).filter(s => s.kind === 'moves')
    if (run.kind !== 'moves' || !run.line) throw new Error('not resolved')
    const html = render({ text: 'Then 3.Bc4 Nf6 4.Qxf7#.', active: { line: run.line, index: 1 } })
    expect(html).toContain('<button type="button" class="mv" data-state="trail" aria-label="Show 3.Bc4 on the board">3.Bc4</button>')
    expect(html).toContain('<button type="button" class="mv" aria-current="step" aria-label="Show 3...Nf6 on the board">Nf6</button>')
    expect(html).toContain('<button type="button" class="mv" aria-label="Show 4.Qxf7# on the board">4.Qxf7#</button>')
  })

  it('names jump buttons "Go to … in the game" only for the moves the game played', () => {
    const jump = render({ text: 'Then 3.Bc4 Nf6 4.Bxf7+.', mode: 'jump', onJumpToPly: noop })
    expect(jump).toContain('aria-label="Go to 3.Bc4 in the game"')
    expect(jump).toContain('aria-label="Go to 3...Nf6 in the game"')
    expect(jump).toContain('aria-label="Show 4.Bxf7+ on the board"') // past the game prefix: previews
    // Without a handler, or in preview mode, nothing jumps.
    expect(render({ text: 'Then 3.Bc4.', mode: 'jump' })).toContain('Show 3.Bc4 on the board')
    expect(render({ text: 'Then 3.Bc4.', onJumpToPly: noop })).toContain('Show 3.Bc4 on the board')
  })

  it('renders the explained move as plain ink text, not a link', () => {
    const current = { ...skeleton[4], classification: 'best' } as never
    const html = render({ text: '3.Bc4 develops the bishop.', context: { skeleton, current } })
    expect(html).toBe('<span class="whitespace-nowrap"><span class="mv-self">3.Bc4</span></span> develops the bishop.')
  })

  it('leaves unresolvable references as plain text and never as a link', () => {
    const html = render({ text: 'Later 40.Qh5 wins.' })
    expect(html).not.toContain('<button')
    expect(html).toContain('<span class="mv-plain">40.Qh5</span>')
  })

  it('gives the spoken name without the engine symbol and with the move number', () => {
    const html = render({ text: 'After 4.Qxf7#!! it ends.' })
    expect(html).toContain('>4.Qxf7#!!</button>')
    expect(html).toContain('aria-label="Show 4.Qxf7# on the board"')
  })
})

describe('square names', () => {
  it('marks the squares named in plain text when the caller listens', () => {
    const html = render({ text: 'The knight on d5 eyes f6.', onSquares: noop })
    expect(html).toContain('<span class="sq-name">d5</span>')
    expect(html).toContain('<span class="sq-name">f6</span>')
  })

  it('leaves square names plain without a listener, and never marks a move', () => {
    expect(render({ text: 'The knight on d5 eyes f6.' })).not.toContain('sq-name')
    const html = render({ text: 'After 1.e4 the pawn on e4 is strong.', onSquares: noop })
    expect(html.match(/sq-name/g)?.length).toBe(1)
  })
})
