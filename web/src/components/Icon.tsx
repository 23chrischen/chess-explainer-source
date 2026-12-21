import type { ReactNode, SVGProps } from 'react'

import { ICON_PATHS, type ClassIcon } from '../lib/classification'

const UI_ICONS = {
  first: <path d="M5 4.5v11M15 5l-6 5 6 5" />,
  prev: <path d="M12.5 4.5L7 10l5.5 5.5" />,
  next: <path d="M7.5 4.5L13 10l-5.5 5.5" />,
  last: <path d="M15 4.5v11M5 5l6 5-6 5" />,
  flip: <path d="M6.5 3.5v13M3.5 6.5l3-3 3 3M13.5 16.5v-13M10.5 13.5l3 3 3-3" />,
  arrows: <path d="M4 16L15 5M9 5h6v6" />,
  plans: (
    <>
      <circle cx="10" cy="10" r="6.5" />
      <circle cx="10" cy="10" r="2.5" />
    </>
  ),
  download: <path d="M10 3.5V13M6 9l4 4 4-4M3.5 13.5v3h13v-3" />,
  upload: <path d="M10 13V3.5M6 7.5l4-4 4 4M3.5 13.5v3h13v-3" />,
  keyboard: (
    <>
      <rect x="2.5" y="5" width="15" height="10" rx="2" />
      <path d="M5.5 8h.01M8.5 8h.01M11.5 8h.01M14.5 8h.01M6.5 12h7" />
    </>
  ),
  more: (
    <>
      <circle cx="4.5" cy="10" r="1.25" fill="currentColor" stroke="none" />
      <circle cx="10" cy="10" r="1.25" fill="currentColor" stroke="none" />
      <circle cx="15.5" cy="10" r="1.25" fill="currentColor" stroke="none" />
    </>
  ),
  close: <path d="M5 5l10 10M15 5L5 15" />,
  back: <path d="M8 5l-5 5 5 5M3.5 10H17" />,
  'arrow-right': <path d="M3.5 10H16M11 5l5 5-5 5" />,
  file: <path d="M11.5 2.5H5.5v15h9V5.5zM11.5 2.5v3h3" />,
  copy: (
    <>
      <rect x="7.5" y="7.5" width="9" height="9" rx="2" />
      <path d="M12.5 7.5V5.5a2 2 0 0 0-2-2h-5a2 2 0 0 0-2 2v5a2 2 0 0 0 2 2h2" />
    </>
  ),
  check: <path d="M4.5 10.5l3.5 3.5 7.5-8" />,
  spinner: (
    <>
      <circle cx="10" cy="10" r="7" opacity="0.28" />
      <path d="M10 3a7 7 0 0 1 7 7" />
    </>
  ),
} satisfies Record<string, ReactNode>

const THIN: ReadonlySet<string> = new Set(['keyboard'])
const CLASS_NAMES = ['class-star', 'class-check', 'class-book', 'class-only', 'class-cross'] as const

export type UiIconName = keyof typeof UI_ICONS
/** `class-*` are the five filled/heavy-stroke class glyphs of the badges (24-unit grid). */
export type IconName = UiIconName | (typeof CLASS_NAMES)[number]

export interface IconProps extends Omit<SVGProps<SVGSVGElement>, 'name' | 'children'> {
  name: IconName
  /** Pixels (16 or 20). Button classes in index.css (`.btn svg`, `.icon-btn svg`) size icons themselves and win over this. */
  size?: number
  /** Accessible name. Icons are `aria-hidden` without it: buttons carry their own `aria-label`. */
  label?: string
}

/** Small stroke icons (20-unit grid, 1.75 stroke, `currentColor`) used across the app, and the class glyphs. */
export function Icon({ name, size = 20, label, ...rest }: IconProps) {
  const a11y = label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': true }
  const common = { width: size, height: size, focusable: false, ...a11y, ...rest } as SVGProps<SVGSVGElement>

  if (name.startsWith('class-')) {
    const icon = name.slice(6) as ClassIcon
    return <svg viewBox="0 0 24 24" {...common} dangerouslySetInnerHTML={{ __html: ICON_PATHS[icon]('currentColor') }} />
  }

  const key = name as UiIconName
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={THIN.has(key) ? 1.5 : 1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      {...common}
      className={[key === 'spinner' && 'animate-spin', rest.className].filter(Boolean).join(' ') || undefined}
    >
      {UI_ICONS[key]}
    </svg>
  )
}
