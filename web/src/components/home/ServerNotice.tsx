import { useEffect, useRef, useState } from 'react'

import { ANALYSIS } from '../../lib/api'
import type { ServerStatus } from '../../types'

export const SERVE_COMMAND = 'chess-explainer serve'

const CODE = 'rounded-sm border border-hairline bg-canvas px-2 py-0.5 font-mono text-[13px] leading-5 text-ink'

export interface ServerNoticeProps {
  /** `null`: no server answered (static hosting). Otherwise the server's own report that it is not ok. */
  status: ServerStatus | null
  className?: string
}

/** A cream callout under the start card when live analysis is not possible: no server at all, or a server whose
 * engine is unavailable (spec §7.21). It gives the command to run and copies it. */
export function ServerNotice({ status, className }: ServerNoticeProps) {
  const [copied, setCopied] = useState(false)
  const timer = useRef<number | undefined>(undefined)
  const code = useRef<HTMLElement>(null)
  useEffect(() => () => window.clearTimeout(timer.current), [])

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(SERVE_COMMAND)
      setCopied(true)
      window.clearTimeout(timer.current)
      timer.current = window.setTimeout(() => setCopied(false), 2000)
    } catch {
      // No clipboard here (an insecure page): select the command so Ctrl+C works.
      if (code.current) window.getSelection()?.selectAllChildren(code.current)
    }
  }

  const command = (
    <code ref={code} className={`${CODE} whitespace-nowrap`}>
      {SERVE_COMMAND}
    </code>
  )
  const down = status !== null // ok:false
  const reason = status?.error?.trim()

  if (ANALYSIS === 'browser') {
    // There is no server to start: the page itself can't analyse here (e.g. it was served without isolation).
    return (
      <div className={['on-color rounded-md bg-cream px-5 py-4', className].filter(Boolean).join(' ')}>
        <h3 className="text-label text-ink">Analysis isn't available here</h3>
        <p className="mt-2 text-ui text-body">
          {reason ? `${reason.replace(/([^.!?])$/, '$1.')} ` : ''}Reports and the classics work without it.
        </p>
      </div>
    )
  }

  return (
    <div className={['on-color rounded-md bg-cream px-5 py-4', className].filter(Boolean).join(' ')}>
      <h3 className="text-label text-ink">{down ? "Stockfish isn't available" : 'Live analysis needs the local engine'}</h3>
      <p className="mt-2 text-ui text-body">
        {down ? (
          <>
            {reason ? `${reason.replace(/([^.!?])$/, '$1.')} ` : ''}Fix it, restart {command}, then reload this page.
          </>
        ) : (
          <>In a terminal, run {command}, then reload this page. Reports and the classics work without it.</>
        )}
      </p>
      <button type="button" className="btn btn-secondary btn-sm mt-3 min-w-[76px] focus-gap" onClick={copy} aria-label={`Copy ${SERVE_COMMAND}`}>
        {copied ? 'Copied' : 'Copy'}
      </button>
      <span role="status" className="sr-only">
        {copied ? 'Command copied' : ''}
      </span>
    </div>
  )
}
