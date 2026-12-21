import { useId, useState } from 'react'

import { STYLE_OPTIONS, type AdviceSettings } from '../../lib/findable'
import { POOLS, modelRating, type Pool } from '../../lib/ratings'
import type { AdviceStyle, Perspective } from '../../types'
import { Dialog } from '../ui/Dialog'
import { Segmented } from '../ui/Segmented'

export interface AdviceSheetProps {
  open: boolean
  onClose: () => void
  settings: AdviceSettings
  onChange: (settings: AdviceSettings) => void
  perspective: Perspective
  /** The levels the human model knows (its bands), to say which one a rating uses. */
  levels: number[]
}

const FIELD =
  'h-11 rounded-sm border border-hairline bg-canvas px-3 text-ui text-ink focus-visible:border-focus focus-visible:shadow-[0_0_0_1px_var(--color-focus)] focus-visible:outline-hidden'

/** "Advice for your level": the rating the "Better was ..." moves are chosen for, and how much value to give up
 * for a move players at that level would find. Changes apply at once, without a new analysis. */
export function AdviceSheet({ open, onClose, settings, onChange, perspective, levels }: AdviceSheetProps) {
  const ids = { title: useId(), rating: useId(), pool: useId(), style: useId() }
  const [text, setText] = useState(settings.rating === null ? '' : String(settings.rating))
  const rating = /^\d{3,4}$/.test(text.trim()) ? Number(text.trim()) : null
  const scale = rating === null ? null : modelRating(rating, settings.pool)
  const band = scale === null || !levels.length ? null : levels.reduce((a, b) => (Math.abs(b - scale) < Math.abs(a - scale) ? b : a))
  const help = STYLE_OPTIONS.find(o => o.value === settings.style)?.help ?? ''
  const whose = perspective === null ? 'both players’ moves' : 'your moves'

  const setRating = (value: string, pool: Pool) => {
    setText(value)
    const parsed = /^\d{3,4}$/.test(value.trim()) ? Number(value.trim()) : null
    if (parsed !== null || value.trim() === '') onChange({ ...settings, rating: parsed, pool })
  }

  return (
    <Dialog open={open} onClose={onClose} labelledBy={ids.title} className="px-5 py-6 md:max-w-[560px] md:p-8">
      <h2 id={ids.title} className="text-title-lg text-ink">
        Advice for your level
      </h2>
      <p className="mt-2 text-ui text-muted">
        “Better was …” suggests a move players at your level would find, when the engine’s favourite is one almost nobody
        sees.
      </p>

      <div className="mt-6 flex flex-wrap items-center gap-x-3 gap-y-2">
        <label htmlFor={ids.rating} className="text-ui font-medium text-ink">
          Your rating
        </label>
        <input
          id={ids.rating}
          inputMode="numeric"
          autoComplete="off"
          value={text}
          placeholder="the game’s"
          onChange={e => setRating(e.target.value, settings.pool)}
          className={`${FIELD} w-28 tabular-nums`}
        />
        <label htmlFor={ids.pool} className="sr-only">
          Rating pool
        </label>
        <select id={ids.pool} value={settings.pool} onChange={e => setRating(text, e.target.value as Pool)} className={FIELD}>
          {POOLS.map(p => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </select>
      </div>
      <p className="mt-2 text-ui text-muted" aria-live="polite">
        {scale === null
          ? `Empty: ${whose} use the ratings the game was analysed with.`
          : `≈ ${scale} on the human model’s scale${band !== null ? `, so advice for ${whose} is for players around ${band}` : ''}.`}
      </p>

      <div className="mt-6 border-t border-hairline pt-5">
        <span id={ids.style} className="block text-ui font-medium text-ink">
          Suggest
        </span>
        <Segmented<AdviceStyle>
          className="mt-2"
          labelledBy={ids.style}
          value={settings.style}
          options={STYLE_OPTIONS}
          onChange={style => onChange({ ...settings, style })}
        />
        <p className="mt-2 text-ui text-muted">{help}</p>
      </div>

      <div className="mt-6 flex justify-end">
        <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>
          Done
        </button>
      </div>
    </Dialog>
  )
}
