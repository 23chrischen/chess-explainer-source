import { useEffect, useId, useRef, useState } from 'react'

import { percent } from '../../lib/findable'
import type { FindChip as Chip } from '../../lib/findChip'
import { Icon } from '../Icon'

export interface FindChipProps {
  chip: Chip
  /** "Based on your rating (1216 Lichess rapid)"; how that maps onto the model shows on hover. */
  basis: { label: string; detail: string; style: string } | null
  /** "Maia-3", or "" when the report does not say. */
  model: string
  /** Opens the advice settings (rating and style). */
  onChange?: () => void
}

/** A person, for "players at your level". */
function PersonIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true" focusable="false" className="flex-none">
      <circle cx="10" cy="6.5" r="3" />
      <path d="M4 17c.7-3.3 3-5.2 6-5.2s5.3 1.9 6 5.2" strokeLinecap="round" />
    </svg>
  )
}

/** The findability label in the class band ("Better 6...Qg5 · found by 11%") and the panel it opens: the share at
 * each rating, the engine's move when another is suggested, the level the advice is for and where the numbers come
 * from. The panel hangs from the band (its nearest positioned box), so it never runs off a phone's screen. */
export function FindChip({ chip, basis, model, onChange }: FindChipProps) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const ids = { panel: useId(), title: useId() }

  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      const target = e.target as Node
      if (!panel.current?.contains(target) && !button.current?.contains(target)) setOpen(false)
    }
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [open])

  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  const max = Math.max(...chip.curve.map(c => c.p), 0.0001)

  return (
    <>
      <button
        ref={button}
        type="button"
        className="inline-flex h-7 max-w-full min-w-0 items-center gap-1.5 rounded-full bg-canvas px-3 text-[13px] leading-5 text-ink shadow-[inset_0_0_0_1px_rgb(24_29_38/0.16)] active:bg-surface-strong"
        aria-expanded={open}
        aria-controls={ids.panel}
        onClick={() => setOpen(!open)}
      >
        <PersonIcon />
        <span className="truncate">
          <span className="font-medium">{chip.label}</span>
          <span>{` · ${chip.detail}`}</span>
        </span>
      </button>
      {open && (
        <div
          ref={panel}
          id={ids.panel}
          role="dialog"
          aria-labelledby={ids.title}
          className="absolute top-full right-0 left-0 z-30 mt-2 rounded-md border border-hairline bg-canvas px-5 py-4 text-left text-ui text-body shadow-popover"
          onKeyDown={e => {
            if (e.key === 'Escape') {
              e.preventDefault()
              close()
            }
          }}
        >
          <div className="flex items-start justify-between gap-3">
            <p id={ids.title} className="text-label text-ink">
              {chip.title}
            </p>
            <button type="button" className="-mt-1 -mr-2 grid size-8 flex-none place-items-center rounded-full text-muted active:bg-surface-strong" aria-label="Close" onClick={close}>
              <Icon name="close" size={16} />
            </button>
          </div>
          {chip.curve.length > 1 && (
            <>
              <p className="mt-1 text-ui text-muted">At each rating:</p>
              <dl className="mt-2 grid grid-cols-[44px_minmax(0,1fr)_40px] items-center gap-x-2.5 gap-y-1.5 tabular-nums">
                {chip.curve.map(({ level, p }) => {
                  const mine = level === chip.level
                  return (
                    <div key={level} className="contents">
                      <dt className={mine ? 'font-medium text-ink' : 'text-muted'}>{level}</dt>
                      <dd className="h-2 overflow-hidden rounded-full bg-surface-strong" aria-hidden="true">
                        <span className={`block h-full rounded-full ${mine ? 'bg-ink' : 'bg-border-strong'}`} style={{ width: `${Math.max(2, (p / max) * 100)}%` }} />
                      </dd>
                      <dd className={`text-right ${mine ? 'font-medium text-ink' : ''}`}>{percent(p)}</dd>
                    </div>
                  )
                })}
              </dl>
            </>
          )}
          {chip.engine && (
            <p className="mt-3 text-ui text-body">{`The engine’s top move, ${chip.engine.ref}, is found by ${percent(chip.engine.p)}.`}</p>
          )}
          {basis && (
            <div className="mt-4 flex items-center justify-between gap-3 border-t border-hairline pt-3">
              <p className="min-w-0 text-ui text-body" title={basis.detail || undefined}>
                {`Based on ${basis.label}`}
                {basis.style && <span className="text-muted">{` · ${basis.style}`}</span>}
              </p>
              {onChange && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm flex-none"
                  onClick={() => {
                    setOpen(false)
                    onChange()
                  }}
                >
                  Change
                </button>
              )}
            </div>
          )}
          <p className="mt-3 text-small text-muted">
            {`Estimates from ${model || 'a human model'}, trained on Lichess games.`}
          </p>
        </div>
      )}
    </>
  )
}
