import type { CSSProperties } from 'react'

import { CLASSES, classStyle, ICON_PATHS } from '../lib/classification'
import type { Classification } from '../types'

export type BadgeSize = 12 | 16 | 18 | 24 | 28 | 32

export interface BadgeProps {
  /** A classification, or a class string from a newer report (it falls back to `good`'s look). */
  cls: Classification | string
  /** Pixels: 18 for lists, rails and tables, 32 on a band, 28 for the specimen. */
  size?: BadgeSize
  /** Name for assistive tech. Badges are `aria-hidden` unless they carry this, because the label is normally
   * printed next to them. */
  label?: string
  /** Adds the 2px white ring that separates a badge from a filled class band (`.on-fill` does the same from CSS). */
  halo?: boolean
  className?: string
  /** Extra inline style, e.g. a measured `--size` or a position (the mini board uses both). */
  style?: CSSProperties
}

/** The classification badge: a round chip with the class's glyph or icon. Colours come from `CLASSES` through the
 * `--b-bg` / `--b-fg` custom properties that `.badge` (index.css) reads; `good` and `miss` also get their hollow ring. */
export function Badge({ cls, size = 18, label, halo, className, style: extra }: BadgeProps) {
  const style = classStyle(cls)
  const ringKind = !style.ring ? undefined : style.ring.color === CLASSES.miss.ring?.color ? 'miss' : 'good'
  const css = { '--b-bg': style.bg, '--b-fg': style.fg, ...(halo && { '--b-ring': '0 0 0 2px var(--color-white)' }), ...extra } as CSSProperties
  const classes = ['badge', size !== 18 && `s${size}`, className].filter(Boolean).join(' ')
  const a11y = label ? ({ role: 'img', 'aria-label': label } as const) : ({ 'aria-hidden': true } as const)

  return (
    <span className={classes} style={css} data-ring={ringKind} data-class={cls} {...a11y}>
      {style.icon ? (
        <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" dangerouslySetInnerHTML={{ __html: ICON_PATHS[style.icon]('currentColor') }} />
      ) : (
        style.glyph
      )}
    </span>
  )
}
