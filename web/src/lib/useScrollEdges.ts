// Scroll fades (§2.1 `.scroll-y` / `.scroll-x`): the CSS fades an edge when
// the element carries `data-fade-top|bottom|left|right`. These helpers set
// those attributes from the scroll position, without re-rendering React.

import { useCallback } from 'react'

export type ScrollAxis = 'y' | 'x'

const EDGES = {
  y: ['data-fade-top', 'data-fade-bottom'],
  x: ['data-fade-left', 'data-fade-right'],
} as const

/** Tolerance for sub-pixel scroll positions. */
const SLOP = 1

/** Keep the fade attributes of `el` in step with its scroll position and
 * content. Returns the cleanup. Also usable inside any ref callback or effect. */
export function watchScrollEdges(el: HTMLElement, axis: ScrollAxis = 'y'): () => void {
  const [start, end] = EDGES[axis]
  let frame = 0
  const update = () => {
    frame = 0
    const pos = axis === 'y' ? el.scrollTop : el.scrollLeft
    const size = axis === 'y' ? el.clientHeight : el.clientWidth
    const content = axis === 'y' ? el.scrollHeight : el.scrollWidth
    el.toggleAttribute(start, pos > SLOP)
    el.toggleAttribute(end, pos + size < content - SLOP)
  }
  const schedule = () => {
    if (!frame) frame = requestAnimationFrame(update)
  }
  update()
  el.addEventListener('scroll', schedule, { passive: true })
  // The element's own size and its content's size both change what can scroll.
  const resize = new ResizeObserver(schedule)
  resize.observe(el)
  const observeChildren = () => Array.from(el.children).forEach(child => resize.observe(child))
  observeChildren()
  const mutation = new MutationObserver(() => {
    observeChildren()
    schedule()
  })
  mutation.observe(el, { childList: true, subtree: true, characterData: true })
  return () => {
    if (frame) cancelAnimationFrame(frame)
    el.removeEventListener('scroll', schedule)
    resize.disconnect()
    mutation.disconnect()
    el.removeAttribute(start)
    el.removeAttribute(end)
  }
}

/** A ref callback that fades the edges of a scroll area: `<div ref={useScrollEdges('y')} className="scroll-y">`.
 * To also keep the element, call `watchScrollEdges` from your own ref callback. */
export function useScrollEdges(axis: ScrollAxis = 'y'): (el: HTMLElement | null) => (() => void) | undefined {
  return useCallback(
    (el: HTMLElement | null) => (el ? watchScrollEdges(el, axis) : undefined),
    [axis],
  )
}

/** The scroll position that centres an item of `itemSize` at `itemStart`
 * (both measured in the scroller's content), or `current` when it should stay
 * put: with `onlyIfOutside`, an item that is already fully visible. */
export function centeredScroll(
  itemStart: number,
  itemSize: number,
  viewSize: number,
  current: number,
  onlyIfOutside = false,
): number {
  if (onlyIfOutside && itemStart >= current && itemStart + itemSize <= current + viewSize) return current
  return Math.max(0, itemStart - (viewSize - itemSize) / 2)
}

/** Scroll `container` so `item` is centred along `axis`, by setting scrollTop /
 * scrollLeft (never scrollIntoView, which would scroll the page too). With
 * `onlyIfOutside`, nothing moves while the item is already fully visible. */
export function centerInScroller(
  container: HTMLElement,
  item: HTMLElement,
  axis: ScrollAxis,
  onlyIfOutside = false,
): void {
  const box = container.getBoundingClientRect()
  const rect = item.getBoundingClientRect()
  const y = axis === 'y'
  // Positions inside the content: relative to the padding box, which a border offsets.
  const itemStart = y
    ? rect.top - box.top - container.clientTop + container.scrollTop
    : rect.left - box.left - container.clientLeft + container.scrollLeft
  const target = centeredScroll(
    itemStart,
    y ? rect.height : rect.width,
    y ? container.clientHeight : container.clientWidth,
    y ? container.scrollTop : container.scrollLeft,
    onlyIfOutside,
  )
  if (y) container.scrollTop = target
  else container.scrollLeft = target
}
