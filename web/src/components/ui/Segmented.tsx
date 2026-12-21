import { useRef, type KeyboardEvent } from 'react'

import './Segmented.css'

export interface SegmentedOption<T extends string> {
  value: T
  label: string
}

export interface SegmentedProps<T extends string> {
  value: T
  options: readonly SegmentedOption<T>[]
  onChange: (value: T) => void
  /** Name of the group for assistive tech, when no visible label is wired up with `labelledBy`. */
  label?: string
  labelledBy?: string
  className?: string
}

/** A radio group drawn as one hairline track of segments (Point of view, shortcut On / Off). Arrow keys move
 * the selection, and only the selected segment is in the Tab order. */
export function Segmented<T extends string>({ value, options, onChange, label, labelledBy, className }: SegmentedProps<T>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])

  const choose = (index: number) => {
    const next = options[(index + options.length) % options.length]
    onChange(next.value)
    refs.current[(index + options.length) % options.length]?.focus()
  }

  const onKeyDown = (e: KeyboardEvent, index: number) => {
    switch (e.key) {
      case 'ArrowRight':
      case 'ArrowDown':
        choose(index + 1)
        break
      case 'ArrowLeft':
      case 'ArrowUp':
        choose(index - 1)
        break
      case 'Home':
        choose(0)
        break
      case 'End':
        choose(options.length - 1)
        break
      default:
        return
    }
    e.preventDefault()
  }

  return (
    <div role="radiogroup" aria-label={label} aria-labelledby={labelledBy} className={['seg', className].filter(Boolean).join(' ')}>
      {options.map((option, i) => {
        const checked = option.value === value
        return (
          <button
            key={option.value}
            ref={node => {
              refs.current[i] = node
            }}
            type="button"
            role="radio"
            aria-checked={checked}
            tabIndex={checked ? 0 : -1}
            className="seg-item"
            onClick={() => onChange(option.value)}
            onKeyDown={e => onKeyDown(e, i)}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}
