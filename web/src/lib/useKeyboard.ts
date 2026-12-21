import { useEffect, useRef } from 'react'

export type KeyHandler = (e: KeyboardEvent) => boolean | void

export interface KeyboardOptions {
  enabled?: boolean
  /** Single-character shortcuts (N, [, ], F, A, ?). Off leaves ←, →, Home, End and Esc (WCAG 2.1.4). */
  singleKeys?: boolean
  /** The workspace does not scroll the page (≥ 1024), so Home and End are free to use. */
  workspaceFixed?: boolean
}

/** Keys that are never handled globally: the page and focused controls need them. */
const NEVER = new Set(['ArrowUp', 'ArrowDown', ' ', 'Spacebar'])

/** Where a key is left alone: fields, dialogs, menus, the graph slider. */
const OWN_KEYS = '[role="dialog"], [role="menu"], [role="slider"], [contenteditable]'

/** Can a shortcut for `key` be active with these settings? */
export function keyAllowed(key: string, { singleKeys = true, workspaceFixed = true }: KeyboardOptions = {}): boolean {
  if (NEVER.has(key)) return false
  if (!singleKeys && [...key].length === 1) return false
  if (!workspaceFixed && (key === 'Home' || key === 'End')) return false
  return true
}

/** Is focus somewhere that handles its own keys? */
export function inOwnKeys(target: EventTarget | null): boolean {
  const el = target as Partial<HTMLElement> | null
  if (!el || typeof el.closest !== 'function') return false
  if (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName ?? '')) return true
  return el.closest(OWN_KEYS) !== null
}

/** Global keyboard shortcuts. Handlers are looked up by `KeyboardEvent.key`
 * ("ArrowLeft", "n", "N", "?"); return false from one to let the event
 * through. Ignored inside fields, dialogs, menus and sliders, with Ctrl, ⌘ or
 * Alt, and for auto-repeat except on ← and →. */
export function useKeyboard(handlers: Record<string, KeyHandler>, options: KeyboardOptions = {}) {
  const ref = useRef(handlers)
  useEffect(() => {
    ref.current = handlers
  })
  const { enabled = true, singleKeys = true, workspaceFixed = true } = options
  useEffect(() => {
    if (!enabled) return
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.repeat && e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
      if (!keyAllowed(e.key, { singleKeys, workspaceFixed })) return
      if (inOwnKeys(e.target)) return
      const handler = ref.current[e.key]
      if (handler && handler(e) !== false) e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [enabled, singleKeys, workspaceFixed])
}
