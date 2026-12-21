import { useId } from 'react'

import { gameLabel, type PgnGame } from '../../lib/pgn'

export interface GamePickerProps {
  games: PgnGame[]
  /** 1-based, as the server's `game` option counts. */
  value: number
  onChange: (index: number) => void
  className?: string
}

/** Which game of a multi-game PGN to analyse (spec §7.21). The text of every game is sent; the server picks one. */
export function GamePicker({ games, value, onChange, className }: GamePickerProps) {
  const id = useId()
  return (
    <div className={className}>
      <label htmlFor={id} className="block text-ui font-medium text-ink">
        This PGN has {games.length} games
      </label>
      <div className="relative mt-2">
        <select
          id={id}
          value={value}
          onChange={e => onChange(Number(e.target.value))}
          className="h-11 w-full appearance-none truncate rounded-sm border border-hairline bg-canvas pr-10 pl-4 text-ui text-ink focus-visible:border-focus focus-visible:shadow-[0_0_0_1px_var(--color-focus)] focus-visible:outline-hidden"
        >
          {games.map(game => (
            <option key={game.index} value={game.index}>
              {gameLabel(game)}
            </option>
          ))}
        </select>
        <svg
          viewBox="0 0 20 20"
          width="20"
          height="20"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
          className="pointer-events-none absolute top-3 right-3 text-ink"
        >
          <path d="M5 8l5 5 5-5" />
        </svg>
      </div>
    </div>
  )
}
