import { useId, type ReactNode } from 'react'

import { Dialog } from './ui/Dialog'
import { Segmented } from './ui/Segmented'

export interface ShortcutSheetProps {
  open: boolean
  onClose: () => void
  /** Single-key shortcuts (N, [, ], F, A, ?) are on. */
  singleKeys: boolean
  onSingleKeys: (on: boolean) => void
  /** Home and End work only on the fixed workspace (≥ 1024); elsewhere the page keeps them. */
  homeEnd: boolean
}

type KeyGroup = ReactNode[]

const key = (label: string, spoken?: string) => (
  <kbd key={label} className="kbd" aria-label={spoken}>
    {label}
  </kbd>
)

/** One row: the action on the left, its keys on the right. `keys` are groups of alternatives separated by "then" or
 * a plain space ("← →" are two keys that do two things). */
function Row({ action, keys }: { action: string; keys: KeyGroup }) {
  return (
    <li className="flex min-h-9 items-center justify-between gap-4 border-b border-hairline py-1.5 text-ui text-body">
      <span>{action}</span>
      <span className="flex flex-none items-center gap-1">{keys}</span>
    </li>
  )
}

const PLAIN = (text: string) => (
  <span key={text} className="px-1 text-small text-muted">
    {text}
  </span>
)

/** The keyboard shortcuts as a dialog (spec §7.22, §10), with the switch for the single-key ones (WCAG 2.1.4). */
export function ShortcutSheet({ open, onClose, singleKeys, onSingleKeys, homeEnd }: ShortcutSheetProps) {
  const title = useId()
  const toggle = useId()

  return (
    <Dialog open={open} onClose={onClose} labelledBy={title} initialFocus="[data-autofocus]" className="px-5 py-6 md:max-w-[640px] md:p-8">
      <h2 id={title} className="text-title-lg text-ink">
        Keyboard shortcuts
      </h2>

      <div className="mt-6 grid gap-x-8 gap-y-6 md:grid-cols-2">
        <section aria-label="Moving through the game">
          <h3 className="text-micro text-muted uppercase">Moving through the game</h3>
          <ul className="mt-2 border-t border-hairline">
            <Row action="Previous or next move" keys={[key('←', 'Left arrow'), key('→', 'Right arrow')]} />
            {homeEnd && <Row action="Overview, or the last move" keys={[key('Home'), key('End')]} />}
            <Row action="Next or previous mistake" keys={[key('N'), key('Shift+N', 'Shift N')]} />
            <Row action="Previous or next key moment" keys={[key('[', 'Left bracket'), key(']', 'Right bracket')]} />
            <Row action="Flip the board" keys={[key('F')]} />
            <Row action="Engine arrows on or off" keys={[key('A')]} />
            <Row action="Plan marks on or off" keys={[key('P')]} />
            <Row action="Show this list" keys={[key('?', 'Question mark')]} />
          </ul>
        </section>

        <section aria-label="Lines on the board">
          <h3 className="text-micro text-muted uppercase">Lines on the board</h3>
          <ul className="mt-2 border-t border-hairline">
            <Row action="Play a blue move" keys={[key('Tab'), PLAIN('then'), key('Enter')]} />
            <Row action="Previous or next move of the line" keys={[key('←', 'Left arrow'), key('→', 'Right arrow')]} />
            {homeEnd && <Row action="Start or end of the line" keys={[key('Home'), key('End')]} />}
            <Row action="Back to the game" keys={[key('Esc', 'Escape')]} />
            <Row action="Leave the line and jump" keys={[key('N'), key('['), key(']')]} />
            <Row action="Next-move arrow on or off" keys={[key('A')]} />
          </ul>
        </section>
      </div>

      <div className="mt-6 border-t border-hairline pt-5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <span id={toggle} className="text-ui font-medium text-ink">
            Single-key shortcuts
          </span>
          <Segmented<'on' | 'off'>
            labelledBy={toggle}
            value={singleKeys ? 'on' : 'off'}
            options={[
              { value: 'on', label: 'On' },
              { value: 'off', label: 'Off' },
            ]}
            onChange={value => onSingleKeys(value === 'on')}
          />
        </div>
        <p className="mt-2 max-w-[44em] text-small text-muted">
          Turn off if you use speech input or a screen reader that sends letters. Arrow keys and Esc keep working.
        </p>
        <div className="mt-5 flex justify-end">
          <button type="button" className="btn btn-secondary btn-sm" data-autofocus="" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </Dialog>
  )
}
