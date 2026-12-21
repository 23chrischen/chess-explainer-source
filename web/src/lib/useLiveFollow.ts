// "Follow live" (spec §8.4): while a game streams in, the board follows the
// newest analysed move until the reader navigates somewhere themselves.
//
// Navigation is detected by watching what the reader can see (ply, preview,
// overview) rather than by wrapping every handler: anything that changes
// those and was not our own jump (a cell, a rail chip, a graph scrub, a link,
// N, [, the arrow keys, the Overview button) turns following off.

import { useCallback, useEffect, useRef, useState } from 'react'

import type { MoveSkeleton } from '../types'

export interface LiveFollowInput {
  /** The analysis is running (connecting, queued or analysing). */
  live: boolean
  /** Moves analysed from the start; the newest is at this ply. */
  analysed: number
  /** What the reader sees now. */
  ply: number
  previewing: boolean
  overview: boolean
  goTo: (ply: number) => void
  /** A new game starts following again. */
  skeleton: MoveSkeleton[]
}

interface Expected {
  skeleton: MoveSkeleton[]
  ply: number
  previewing: boolean
  overview: boolean
}

export function useLiveFollow({ live, analysed, ply, previewing, overview, goTo, skeleton }: LiveFollowInput) {
  const [following, setFollowing] = useState(live)
  // What the view should be if only we have moved it; any difference is the reader.
  const expected = useRef<Expected>({ skeleton, ply, previewing, overview })
  // The ply of our latest jump, so announcements can skip it (§11: follow-live jumps are never announced).
  const jumpedTo = useRef<number | null>(null)

  // A different game starts over, following again (two empty skeletons are both "no game yet").
  const [game, setGame] = useState(skeleton)
  if (game !== skeleton && (game.length > 0 || skeleton.length > 0)) {
    setGame(skeleton)
    setFollowing(live)
  }

  const jump = useCallback(
    (to: number) => {
      expected.current = { skeleton: expected.current.skeleton, ply: to, previewing: false, overview: false }
      jumpedTo.current = to
      goTo(to)
    },
    [goTo],
  )

  useEffect(() => {
    const seen = expected.current
    if (seen.skeleton !== skeleton && (seen.skeleton.length > 0 || skeleton.length > 0)) {
      expected.current = { skeleton, ply, previewing, overview }
      jumpedTo.current = null
      return
    }
    if (ply !== seen.ply || previewing !== seen.previewing || overview !== seen.overview) {
      // The reader moved: stop following.
      expected.current = { skeleton, ply, previewing, overview }
      jumpedTo.current = null
      // The reader's navigation is only observable as a change of what they see.
      // oxlint-disable-next-line react/set-state-in-effect
      if (following) setFollowing(false)
      return
    }
    // A move arrived (or following was switched on): show the newest.
    if (following && live && analysed > 0 && (ply !== analysed || previewing || overview)) jump(analysed)
  }, [skeleton, ply, previewing, overview, analysed, following, live, jump])

  /** The Follow live button: on jumps to the newest analysed move and keeps following; off lets go. */
  const setFollow = useCallback(
    (on: boolean) => {
      setFollowing(on)
      if (on && analysed > 0) jump(analysed)
    },
    [analysed, jump],
  )

  /** Was the latest change to this ply our own jump? Such jumps are never announced. */
  const wasFollowJump = useCallback((at: number) => jumpedTo.current === at, [])

  return { following: following && live, setFollow, wasFollowJump }
}
