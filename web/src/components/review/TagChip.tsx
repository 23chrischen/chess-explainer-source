import { useId } from 'react'

import { humanTag } from '../../lib/format'
import { tagInfo } from '../../lib/tagInfo'

/** One tag chip. When the tag is known, hovering or focusing it (Tab) shows what it means; unknown tags stay plain text. */
export function TagChip({ tag }: { tag: string }) {
  const id = useId()
  const info = tagInfo(tag)
  const base = 'inline-flex h-6 items-center rounded-sm border border-hairline px-2 text-small font-medium text-muted'
  if (!info) return <li className={base}>{humanTag(tag)}</li>
  return (
    <li className={`${base} group relative cursor-help focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus`} tabIndex={0} aria-describedby={id}>
      {humanTag(tag)}
      <span
        id={id}
        role="tooltip"
        className="pointer-events-none invisible absolute bottom-full left-0 z-10 mb-1 w-max max-w-64 rounded-sm bg-ink px-2 py-1.5 text-small font-normal text-white opacity-0 shadow-md transition-opacity group-hover:visible group-hover:opacity-100 group-focus-visible:visible group-focus-visible:opacity-100"
      >
        {info}
      </span>
    </li>
  )
}
