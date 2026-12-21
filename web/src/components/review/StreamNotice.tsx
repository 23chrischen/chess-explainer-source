import type { ReactNode } from 'react'

import { Icon } from '../Icon'

export interface StreamNoticeProps {
  /** `error`: the engine or the server reported a problem. `lost`: the stream dropped. */
  kind: 'error' | 'lost'
  /** The server's message, verbatim (kind `error`). */
  message?: string
  /** How many moves were analysed before it stopped. */
  analysed: number
  onAgain: () => void
  onDismiss: () => void
}

/** Plain text with `code` spans for the backticked parts of a sentence. */
function withCode(text: string): ReactNode[] {
  return text.split(/`([^`]+)`/).map((part, i) =>
    i % 2 ? (
      <code key={i} className="rounded-sm border border-hairline bg-canvas px-1.5 py-px font-mono text-[13px] leading-5 text-ink">
        {part}
      </code>
    ) : (
      part
    ),
  )
}

function stayReadable(analysed: number): string {
  if (analysed <= 0) return ''
  return analysed === 1 ? 'The 1 move analysed so far stays readable.' : `The ${analysed} moves analysed so far stay readable.`
}

/** A cream callout at the top of the card or the overview when a live analysis fails (spec §7.20). It is a
 * `role="alert"`, so it is announced when it appears. */
export function StreamNotice({ kind, message, analysed, onAgain, onDismiss }: StreamNoticeProps) {
  const title = kind === 'lost' ? 'Lost the connection to the engine' : 'Analysis stopped'
  const lead = kind === 'lost' ? 'Is `chess-explainer serve` still running?' : (message ?? '').trim().replace(/([^.!?])$/, '$1.')
  const body = [lead, stayReadable(analysed)].filter(Boolean).join(' ')

  return (
    <div role="alert" className="on-color mb-4 flex items-start gap-3 rounded-md bg-cream px-5 py-4">
      <div className="flex min-w-0 flex-1 flex-col items-start gap-2">
        <p className="text-label text-ink">{title}</p>
        {body && <p className="text-ui text-body">{withCode(body)}</p>}
        <button type="button" className="btn btn-secondary btn-sm focus-gap" onClick={onAgain}>
          Analyse again
        </button>
      </div>
      <button type="button" className="icon-btn h-9 w-9 focus-gap" aria-label="Dismiss" onClick={onDismiss}>
        <Icon name="close" />
      </button>
    </div>
  )
}
