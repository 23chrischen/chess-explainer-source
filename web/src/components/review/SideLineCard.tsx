import { useMemo } from 'react'

import type { ExploreState } from '../../lib/useExplore'
import type { MoveSkeleton, Perspective } from '../../types'
import type { MoveTextProps } from '../MoveText'
import { ExplanationCard } from './ExplanationCard'

export interface SideLineCardProps {
  state: ExploreState
  perspective: Perspective
  /** The game's moves, for links in the text. */
  skeleton: MoveSkeleton[]
  textShown: boolean
  onToggleText: () => void
  active?: MoveTextProps['active']
  onPlayLine: MoveTextProps['onPlayLine']
}

/** The card for a move of the reader's own line: the engine's verdict and lines, the written explanation behind a
 * toggle, and a quiet placeholder while it is worked out. */
export function SideLineCard({ state, perspective, skeleton, textShown, onToggleText, active, onPlayLine }: SideLineCardProps) {
  const move = state.status === 'ready' ? state.move : undefined
  const context = useMemo(() => ({ skeleton, current: move }), [skeleton, move])
  if (state.status === 'ready') {
    return (
      <ExplanationCard
        move={state.move}
        skeleton={state.move}
        context={context}
        keyMoment={null}
        perspective={perspective}
        active={active}
        onPlayLine={onPlayLine}
        pending={null}
        notice={null}
        explain={{ shown: textShown, onToggle: onToggleText }}
      />
    )
  }
  return (
    <article aria-label={`Your move ${state.ref}`} className="pt-1" aria-busy={state.status === 'loading'}>
      <p className="text-ui text-muted">Your line</p>
      <h2 className="mt-1 text-title-lg text-ink text-pretty">
        <span className="mv-self">{state.ref}</span>
      </h2>
      {state.status === 'loading' ? (
        <>
          <p className="mt-4 max-w-reading text-reading text-body">Stockfish is looking at this move…</p>
          <div className="mt-4 flex flex-col gap-3" aria-hidden="true">
            {['100%', '92%', '64%'].map(width => (
              <div key={width} className="h-3 rounded-sm bg-surface-strong" style={{ width }} />
            ))}
          </div>
        </>
      ) : (
        <p className="mt-4 max-w-reading text-reading text-body text-pretty">{state.message}</p>
      )}
    </article>
  )
}
