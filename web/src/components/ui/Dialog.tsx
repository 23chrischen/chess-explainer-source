import { useEffect, useRef, type KeyboardEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

export interface DialogProps {
  open: boolean
  /** Esc, the scrim and the Close buttons ask for this; the owner decides what closing means. */
  onClose: () => void
  /** The dialog's accessible name, usually the id of its title. */
  labelledBy: string
  children: ReactNode
  /** The panel's own classes: width and padding. */
  className?: string
  /** Where focus lands when it opens: a selector inside the dialog (default: the first control). */
  initialFocus?: string
  /** Pressing the scrim closes the dialog (default). Off for dialogs that need an answer. */
  scrimCloses?: boolean
}

const FOCUSABLE = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',')

function focusables(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(el => !el.hasAttribute('hidden') && el.getClientRects().length > 0)
}

/** A modal dialog (spec §7.22): `role="dialog" aria-modal`, a scrim of ink at 32%, focus trapped inside and returned
 * to the control that opened it, Esc closes. A centred card from 768px up and a sheet from the bottom on a phone. */
export function Dialog({ open, onClose, labelledBy, children, className, initialFocus, scrimCloses = true }: DialogProps) {
  const panel = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  useEffect(() => {
    close.current = onClose
  })

  // Focus moves in on open and back out on close; the page behind does not scroll meanwhile.
  useEffect(() => {
    if (!open) return undefined
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const el = panel.current
    const first = (initialFocus && el?.querySelector<HTMLElement>(initialFocus)) || (el && focusables(el)[0]) || el
    first?.focus({ preventScroll: true })
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = overflow
      if (opener?.isConnected) opener.focus({ preventScroll: true })
    }
  }, [open, initialFocus])

  // Esc works wherever focus has got to (the scrim, the body).
  useEffect(() => {
    if (!open) return undefined
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return
      e.preventDefault()
      close.current()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  if (!open) return null

  const trap = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'Tab' || !panel.current) return
    const items = focusables(panel.current)
    if (!items.length) {
      e.preventDefault()
      return
    }
    const first = items[0]
    const last = items[items.length - 1]
    const active = document.activeElement
    if (e.shiftKey && (active === first || active === panel.current)) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && active === last) {
      e.preventDefault()
      first.focus()
    }
  }

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-[rgb(24_29_38/0.32)] md:items-center md:p-6"
      onPointerDown={e => {
        if (scrimCloses && e.target === e.currentTarget) close.current()
      }}
    >
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        tabIndex={-1}
        onKeyDown={trap}
        className={[
          'max-h-[calc(100dvh-48px)] w-full overflow-y-auto overscroll-contain bg-canvas shadow-popover',
          'rounded-t-lg pb-[env(safe-area-inset-bottom)] md:rounded-lg md:pb-0',
          className,
        ]
          .filter(Boolean)
          .join(' ')}
      >
        {children}
      </div>
    </div>,
    document.body,
  )
}
