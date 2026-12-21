import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'

import { Icon } from '../Icon'

export interface OverflowItem {
  id: string
  label: string
  /** The state shown on the right, muted: "On" / "Off". */
  state?: string
  /** A toggle (Engine arrows): exposed as a menu checkbox. */
  checked?: boolean
  /** Focusable but inert, so a screen reader still finds it (Export JSON while analysing). */
  disabled?: boolean
  onSelect: () => void
}

export interface OverflowMenuProps {
  items: OverflowItem[]
  /** The ⋯ button's accessible name. */
  label?: string
  className?: string
}

/** The ⋯ menu of the touch top bars (spec §7.23): a popover right under its button, 240 wide, with 44px items.
 * Arrow keys move through the items, Esc closes and returns focus to the button. */
export function OverflowMenu({ items, label = 'More actions', className }: OverflowMenuProps) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const menuId = useId()

  const close = useCallback((refocus: boolean) => {
    setOpen(false)
    if (refocus) button.current?.focus()
  }, [])

  const enabled = () => Array.from(list.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? [])

  // Focus the first item on open; a press outside, or focus leaving, closes it.
  useEffect(() => {
    if (!open) return undefined
    enabled()[0]?.focus()
    const onPointer = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    const onFocus = (e: FocusEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('focusin', onFocus)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('focusin', onFocus)
    }
  }, [open])

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const nodes = enabled()
    const at = nodes.indexOf(document.activeElement as HTMLElement)
    let next: number | null = null
    switch (e.key) {
      case 'ArrowDown':
        next = (at + 1) % nodes.length
        break
      case 'ArrowUp':
        next = (at - 1 + nodes.length) % nodes.length
        break
      case 'Home':
        next = 0
        break
      case 'End':
        next = nodes.length - 1
        break
      case 'Escape':
        e.preventDefault()
        e.stopPropagation()
        close(true)
        return
      case 'Tab':
        close(false)
        return
      default:
        return
    }
    e.preventDefault()
    nodes[next]?.focus()
  }

  const choose = (item: OverflowItem) => {
    if (item.disabled) return
    // Focus returns to the button first, so a dialog the action opens returns here when it closes.
    close(true)
    item.onSelect()
  }

  return (
    <div ref={root} className={['relative', className].filter(Boolean).join(' ')}>
      <button
        ref={button}
        type="button"
        className="icon-btn"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen(o => !o)}
        onKeyDown={e => {
          if (e.key === 'ArrowDown' && !open) {
            e.preventDefault()
            setOpen(true)
          }
        }}
      >
        <Icon name="more" />
      </button>
      {open && (
        <div
          ref={list}
          id={menuId}
          role="menu"
          aria-label={label}
          onKeyDown={onKeyDown}
          className="absolute top-full right-0 z-40 mt-1 w-60 rounded-md border border-hairline bg-canvas p-1 shadow-popover"
        >
          {items.map(item => (
            <button
              key={item.id}
              type="button"
              role={item.checked === undefined ? 'menuitem' : 'menuitemcheckbox'}
              aria-checked={item.checked}
              aria-disabled={item.disabled || undefined}
              tabIndex={-1}
              onClick={() => choose(item)}
              className="flex h-11 w-full items-center justify-between gap-3 rounded-sm px-4 text-left text-label font-normal text-ink active:bg-surface-strong aria-disabled:text-border-strong"
            >
              <span>{item.label}</span>
              {item.state && <span className="text-ui text-muted">{item.state}</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
