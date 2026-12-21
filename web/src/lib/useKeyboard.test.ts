import { describe, expect, it } from 'vitest'

import { inOwnKeys, keyAllowed } from './useKeyboard'

/** An element-like target: `closest` knows which selectors it sits inside. */
function target(over: { tag?: string; editable?: boolean; inside?: string[] } = {}): EventTarget {
  const inside = over.inside ?? []
  return {
    tagName: over.tag ?? 'DIV',
    isContentEditable: over.editable ?? false,
    closest: (selector: string) => (inside.some(role => selector.includes(`[${role}]`) || selector.includes(`="${role}"`)) ? {} : null),
  } as unknown as EventTarget
}

describe('keyAllowed', () => {
  it('never takes ↑, ↓ or space', () => {
    for (const key of ['ArrowUp', 'ArrowDown', ' ']) {
      expect(keyAllowed(key)).toBe(false)
      expect(keyAllowed(key, { singleKeys: true, workspaceFixed: true })).toBe(false)
    }
  })

  it('allows everything else by default', () => {
    for (const key of ['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Escape', 'n', 'N', '[', ']', 'f', 'a', '?']) {
      expect(keyAllowed(key)).toBe(true)
    }
  })

  it('drops the one-character keys when single-key shortcuts are off, and keeps the rest', () => {
    for (const key of ['n', 'N', '[', ']', 'f', 'a', '?']) expect(keyAllowed(key, { singleKeys: false })).toBe(false)
    for (const key of ['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Escape']) expect(keyAllowed(key, { singleKeys: false })).toBe(true)
  })

  it('drops Home and End unless the workspace is fixed (otherwise they scroll the page)', () => {
    expect(keyAllowed('Home', { workspaceFixed: false })).toBe(false)
    expect(keyAllowed('End', { workspaceFixed: false })).toBe(false)
    expect(keyAllowed('ArrowLeft', { workspaceFixed: false })).toBe(true)
    expect(keyAllowed('Escape', { workspaceFixed: false })).toBe(true)
    expect(keyAllowed('n', { workspaceFixed: false })).toBe(true)
  })
})

describe('inOwnKeys', () => {
  it('leaves fields to themselves', () => {
    expect(inOwnKeys(target({ tag: 'INPUT' }))).toBe(true)
    expect(inOwnKeys(target({ tag: 'TEXTAREA' }))).toBe(true)
    expect(inOwnKeys(target({ tag: 'SELECT' }))).toBe(true)
    expect(inOwnKeys(target({ editable: true }))).toBe(true)
  })

  it('leaves dialogs, menus, sliders and editable regions to themselves', () => {
    expect(inOwnKeys(target({ inside: ['role="dialog"'] }))).toBe(true)
    expect(inOwnKeys(target({ inside: ['role="menu"'] }))).toBe(true)
    expect(inOwnKeys(target({ inside: ['role="slider"'] }))).toBe(true)
    expect(inOwnKeys(target({ inside: ['contenteditable'] }))).toBe(true)
  })

  it('handles keys from anywhere else, including a button or the page', () => {
    expect(inOwnKeys(target({ tag: 'BUTTON' }))).toBe(false)
    expect(inOwnKeys(target())).toBe(false)
    expect(inOwnKeys(null)).toBe(false)
    expect(inOwnKeys({} as EventTarget)).toBe(false) // window, document
  })
})
