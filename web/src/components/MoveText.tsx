import { Fragment, useMemo, type ReactNode } from 'react'

import { gamePrefixLength, linkify, refAt, type LinkContext, type MoveToken, type ResolvedLine } from '../lib/moveLinks'

export interface MoveTextProps {
  text: string
  /** Must be memoised by the caller: linkify is memoised on it. */
  context: LinkContext
  /** `preview`: every move plays its line on the board (the explanation card).
   * `jump`: a move that is part of the game's own moves jumps to that ply
   * (overview, specimen); the rest of its run still previews. */
  mode?: 'preview' | 'jump'
  /** Play `line` on the board up to (and including) move `index`. `el` is the
   * button that was used, so the caller can return focus to it. */
  onPlayLine: (line: ResolvedLine, index: number, el: HTMLElement) => void
  onJumpToPly?: (ply: number) => void
  /** The line being previewed and the move of it on the board, so the link
   * can show it (current move filled, earlier moves of the run as a trail). */
  active?: { line: ResolvedLine; index: number } | null
  /** Pointing at a square named in the text ("the pawn on d5") circles it on the board; null when the pointer
   * leaves. Without it square names are plain text. */
  onSquares?: (squares: string[] | null) => void
}

const SQUARE = /\b[a-h][1-8]\b/g

/** Plain text with the square names in it marked, so pointing at one can circle it on the board. */
function withSquares(text: string, onSquares: MoveTextProps['onSquares'], key: number): ReactNode {
  if (!onSquares) return <Fragment key={key}>{text}</Fragment>
  const out: ReactNode[] = []
  let last = 0
  for (const m of text.matchAll(SQUARE)) {
    const at = m.index ?? 0
    if (at > last) out.push(text.slice(last, at))
    const sq = m[0]
    out.push(
      <span
        key={at}
        className="sq-name"
        onPointerEnter={() => onSquares([sq])}
        onPointerLeave={() => onSquares(null)}
        onClick={() => onSquares([sq])}
      >
        {sq}
      </span>,
    )
    last = at + sq.length
  }
  if (last < text.length) out.push(text.slice(last))
  return <Fragment key={key}>{out}</Fragment>
}

const TRAILING = /^[.,;:!?)\]]+/

/** Spoken name of a move token: "21.Qxh7#", numbered even when written bare, without "?"/"!". */
function spokenRef(token: MoveToken): string {
  return refAt(token.ply, token.san)
}

/** Text with every resolvable move reference turned into a link. A run of
 * moves ("20...Qxe7 21.Qxh7#") is one continuous underline: the spaces carry
 * it (`.mv-run`) and each button draws its own. Punctuation after the run is
 * glued to its last move and is not underlined. */
export function MoveText({ text, context, mode = 'preview', onPlayLine, onJumpToPly, active, onSquares }: MoveTextProps) {
  const segments = useMemo(() => linkify(text, context), [text, context])
  const out: ReactNode[] = []
  let carry = '' // punctuation already rendered with the previous run
  segments.forEach((seg, i) => {
    if (seg.kind === 'text') {
      const rest = carry ? seg.text.slice(carry.length) : seg.text
      carry = ''
      if (rest) out.push(withSquares(rest, onSquares, i))
      return
    }
    const next = segments[i + 1]
    const tail = next && next.kind === 'text' ? (next.text.match(TRAILING)?.[0] ?? '') : ''
    carry = tail
    const line = seg.line
    const lastToken = seg.tokens.length - 1

    if (seg.self) {
      out.push(
        <span key={i} className="whitespace-nowrap">
          <span className="mv-self">{seg.tokens[0].text}</span>
          {tail}
        </span>,
      )
      return
    }
    if (!line) {
      // A link must never fail: moves that match no position stay as text.
      out.push(
        <Fragment key={i}>
          {seg.tokens.slice(0, lastToken).map((t, k) => (
            <Fragment key={k}>
              <span className="mv-plain">{t.text}</span>{' '}
            </Fragment>
          ))}
          <span className="whitespace-nowrap">
            <span className="mv-plain">{seg.tokens[lastToken].text}</span>
            {tail}
          </span>
        </Fragment>,
      )
      return
    }

    const sameRun =
      !!active &&
      active.line.startFen === line.startFen &&
      active.line.steps.length >= line.steps.length &&
      line.steps.every((s, k) => active.line.steps[k]?.uci === s.uci)
    const jumpable = mode === 'jump' && onJumpToPly ? gamePrefixLength(line, context.skeleton) : 0
    const buttons = seg.tokens.map((token, k) => {
      const state = sameRun ? (k === active!.index ? 'current' : k < active!.index ? 'trail' : undefined) : undefined
      const jump = k < jumpable
      return (
        <button
          key={k}
          type="button"
          className="mv"
          data-state={state === 'trail' ? 'trail' : undefined}
          aria-current={state === 'current' ? 'step' : undefined}
          aria-label={jump ? `Go to ${spokenRef(token)} in the game` : `Show ${spokenRef(token)} on the board`}
          onClick={e => (jump ? onJumpToPly!(line.startPly + k) : onPlayLine(line, k, e.currentTarget))}
        >
          {token.text}
        </button>
      )
    })
    out.push(
      <Fragment key={i}>
        {lastToken > 0 && (
          <span className="mv-run">
            {buttons.slice(0, lastToken).map((b, k) => (
              <Fragment key={k}>
                {b}{' '}
              </Fragment>
            ))}
          </span>
        )}
        <span className="whitespace-nowrap">
          {buttons[lastToken]}
          {tail}
        </span>
      </Fragment>,
    )
  })
  return <>{out}</>
}
