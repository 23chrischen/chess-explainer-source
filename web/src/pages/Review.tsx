import type { Key } from '@lichess-org/chessground/types'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { AdviceSheet } from '../components/review/AdviceSheet'
import { AnalysingOverlay } from '../components/review/AnalysingOverlay'
import { ExplanationCard } from '../components/review/ExplanationCard'
import { GameIndex } from '../components/review/GameIndex'
import { KeyMomentRail, type KeyMomentRailProps } from '../components/review/KeyMomentRail'
import { MobileBar, type MobileBarMode } from '../components/review/MobileBar'
import { mobileMiddle } from '../components/review/mobileMiddle'
import { MoveList } from '../components/review/MoveList'
import type { MoveNavProps } from '../components/review/moveNav'
import { MoveStrip } from '../components/review/MoveStrip'
import { Overview } from '../components/review/Overview'
import { PracticeCard } from '../components/review/PracticeCard'
import type { ControlsProps } from '../components/review/Controls'
import type { PreviewStripProps } from '../components/review/PreviewStrip'
import type { StreamNoticeProps } from '../components/review/StreamNotice'
import { Stage } from '../components/review/Stage'
import { LiveRegion } from '../components/LiveRegion'
import { ShortcutSheet } from '../components/ShortcutSheet'
import { TopBar } from '../components/TopBar'
import { boardShapes } from '../lib/boardTheme'
import { boardMoveToUci, legalDests } from '../lib/chess'
import { playOnBoard } from '../lib/explore'
import { replayLine } from '../lib/chess'
import {
  attemptOf,
  checked,
  nextPuzzle,
  puzzlesOf,
  showAnswer,
  startPractice,
  tryMove,
  uncheckable,
  whoseMistakes,
  type Attempt,
  type PracticeState,
  type Puzzle,
} from '../lib/practice'
import { useExplore } from '../lib/useExplore'
import { SideLineCard } from '../components/review/SideLineCard'
import { evalAfter, evalBarData } from '../lib/format'
import { exportReport } from '../lib/exportReport'
import { shareHash } from '../lib/shareLink'
import { gameIdentity, progressLabel, refWithSymbol } from '../lib/format'
import { analysingPly, etaMs, isLive, type GameState } from '../lib/game'
import { gamePlyOfStep, lineLabel, type LinkContext, type ResolvedLine } from '../lib/moveLinks'
import {
  analysedErrors,
  keyMomentPosition,
  nextAction,
  nextError,
  nextKeyMoment,
  nextOfClass,
  nothingLeftMessage,
  railItems,
  startTarget,
  type NavInput,
} from '../lib/navigation'
import { levelsOf, type AdviceSettings } from '../lib/findable'
import { modelName } from '../lib/levels'
import { shownMove } from '../lib/findChip'
import {
  loadAdviceStyle,
  loadExploreText,
  loadPlans,
  loadRating,
  loadShortcuts,
  saveAdviceStyle,
  saveExploreText,
  saveRating,
  saveShortcuts,
  savePlans,
} from '../lib/storage'
import {
  ANNOUNCE_FINISHED,
  announceExit,
  announceMove,
  announceOverview,
  announcePreview,
  announcePreviewStep,
  useAnnouncer,
} from '../lib/useAnnouncer'
import { useKeyboard, type KeyHandler } from '../lib/useKeyboard'
import { useLayout } from '../lib/useLayout'
import { useLiveFollow } from '../lib/useLiveFollow'
import { boardLabel, moveAt, useReview, type PreviewOrigin } from '../lib/useReview'
import type { Classification, Side } from '../types'
import './review.css'
import { anchorIsError, evalFor, pendingInfo, platesFor, progressStatus } from './reviewData'

export interface ReviewProps {
  game: GameState
  /** Where the route puts the reader: the ply (0, the overview, when left out) and whether the overview is open over
   * it. Back and Forward change these. */
  routePly?: number
  routeOverview?: boolean
  /** A line to start playing as soon as the page opens (a move of the Home specimen). */
  initialPreview?: { line: ResolvedLine; index: number } | null
  /** The reader moved: the app keeps the position in the hash, as a new history entry (`push`, a jump) or in place of
   * the current one (`replace`, a step with the arrows). */
  onPosition: (ply: number, overview: boolean, mode: 'push' | 'replace') => void
  /** Leave for Home (the app asks first when an analysis is running). */
  onNewGame: () => void
  onHome: () => void
  onCancel: () => void
  onAgain: () => void
}

/** Brings the board into view on the touch layouts, where it scrolls away while the explanation is read. */
function showStage(reducedMotion: boolean, always = false) {
  const stage = document.getElementById('stage')
  if (!stage || (!always && stage.getBoundingClientRect().top >= 0)) return
  stage.scrollIntoView({ block: 'start', behavior: reducedMotion ? 'auto' : 'smooth' })
}

/** The review screen (spec §6, §8): the stage (plates, eval bar, board, controls) and the panel (graph, rail, moves,
 * explanation or overview), the top bar and the bottom bar of the touch layouts. It owns the review's UI state and
 * works out everything its components show. */
export function Review({ game, routePly = 0, routeOverview = false, initialPreview, onPosition, onNewGame, onHome, onCancel, onAgain }: ReviewProps) {
  const { mode, touchLayout: touch, coarse, reducedMotion } = useLayout()
  const { skeleton, moves: analysed, report, headers } = game
  const total = skeleton.length

  // "Better was ...": the reader may pick another rating or style; the moves are re-chosen here, without a new
  // analysis, and everything below reads the moves as shown.
  const [advice, setAdvice] = useState<AdviceSettings>(() => ({ rating: null, pool: loadRating()?.pool ?? 'chesscom_rapid', style: loadAdviceStyle() }))
  const [adviceOpen, setAdviceOpen] = useState(false)
  const moves = useMemo(() => analysed.map(m => m && shownMove(m, advice, game.perspective)), [analysed, advice, game.perspective])
  const adviceLevels = useMemo(() => {
    const found = analysed.find(m => m?.better?.options.length)?.better
    return found ? levelsOf(found) : []
  }, [analysed])
  const changeAdvice = (next: AdviceSettings) => {
    setAdvice(next)
    saveAdviceStyle(next.style)
    if (next.rating !== null) saveRating(next.rating, next.pool)
  }

  const review = useReview(skeleton, { initialPly: routePly, perspective: game.perspective })
  const { ply, preview, view, orientation, arrowsOn, overview } = review
  const { goTo, goToPosition, overviewOpen, playLine, showLine, stepPreview, previewTo, previewEdge, exitPreview, flip, toggleArrows, toggleOverview } = review
  const { message, announce } = useAnnouncer()

  const [sheetOpen, setSheetOpen] = useState(false)
  const [singleKeys, setSingleKeys] = useState(loadShortcuts)
  const [dismissedAt, setDismissedAt] = useState<number | null>(null)
  // Plan marks: what the text points at (the P key), and the square the reader is pointing at in the text.
  const [plansOn, setPlansOn] = useState(loadPlans)
  const togglePlans = () => {
    setPlansOn(!plansOn)
    savePlans(!plansOn)
  }
  const [pointed, setPointed] = useState<string[] | null>(null)
  useEffect(() => setPointed(null), [ply, preview])

  const live = isLive(game)
  const move = moveAt(moves, ply)
  const skeletonMove = ply > 0 ? skeleton[ply - 1] : undefined
  const active = useMemo(() => (preview ? { line: preview.line, index: preview.index } : null), [preview])

  // --- practice: the reader's mistakes as puzzles --------------------------------

  const puzzles = useMemo(() => (report ? puzzlesOf(moves, game.perspective) : []), [report, moves, game.perspective])
  const [practice, setPractice] = useState<PracticeState | null>(null)
  // The ply practice put the board on: moving anywhere else (the move list, the graph, Back) ends practice.
  const practicePly = useRef<number | null>(null)
  const practiceAt = (puzzle: Puzzle) => {
    practicePly.current = puzzle.ply - 1
    goTo(puzzle.ply - 1)
  }
  const beginPractice = () => {
    const state = startPractice(puzzles)
    if (!state) return
    setPractice(state)
    practiceAt(state.puzzles[0])
    announce(`Practice: position 1 of ${state.puzzles.length}.`)
  }
  const stopPractice = () => {
    practicePly.current = null
    setPractice(null)
    goTo(0)
  }
  useEffect(() => {
    if (practice && ply !== practicePly.current) {
      practicePly.current = null
      setPractice(null)
    }
    // Only a move of the board ends practice, not practice changing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ply])
  /** A move of the puzzle on the board: `kind` 'explore' has the explainer judge it (see useExplore below). */
  const showAttempt = (puzzle: Puzzle, attempt: Attempt, kind: 'explore' | 'better' | 'game') => {
    const steps = replayLine(puzzle.fen, [attempt.uci])
    const anchor = puzzle.ply > 1 ? skeleton[puzzle.ply - 2].ref : ''
    showLine({ startFen: puzzle.fen, startPly: puzzle.ply, steps, inGame: kind === 'game', kind, anchor }, 0)
  }

  // --- what the components read ---------------------------------------------

  const nav = useMemo<NavInput>(() => ({ skeleton, moves, keyMoments: report?.key_moments }), [skeleton, moves, report])
  const keyPlies = useMemo(() => (report ? report.key_moments.map(i => i + 1) : []), [report])
  const moveKeyPlies = useMemo(() => new Set(keyPlies), [keyPlies])
  const previous = ply >= 2 ? moves[ply - 2] : undefined
  const context = useMemo<LinkContext>(() => ({ skeleton, current: move, previous }), [skeleton, move, previous])
  const overviewContext = useMemo<LinkContext>(() => ({ skeleton }), [skeleton])

  const next = nextAction(nav, ply)
  const start = startTarget(nav)
  const startInfo = start ? { ply: start.ply, label: start.refSymbol } : null
  const returnTo = overview && ply > 0 ? { ply, label: refWithSymbol(move ?? skeletonMove!) } : null

  // --- following a live analysis --------------------------------------------

  // A live analysis runs under the overlay, which hides the board, so nothing follows it: the reader stays on the
  // overview (ply 0), and that is what they see first when the overlay lifts.
  const waiting = live
  const { following, setFollow } = useLiveFollow({
    live: false,
    analysed: game.analysed,
    ply,
    previewing: !!preview,
    overview,
    goTo,
    skeleton,
  })

  // --- navigation the reader asked for (announced) ---------------------------

  const go = useCallback(
    (to: number) => {
      goTo(to)
      announce(announceMove(skeleton, moves, to))
    },
    [goTo, announce, skeleton, moves],
  )
  const goVisible = useCallback(
    (to: number) => {
      go(to)
      if (touch) showStage(reducedMotion)
    },
    [go, touch, reducedMotion],
  )

  // Back and Forward step through jumps (a key moment, a move in the list, the overview). A run of arrow steps is one
  // entry too: its first step adds the entry and the rest move it along, so Back returns to where the run started
  // without one press per move. Scrubbing the graph works the same way.
  const navKind = useRef<'jump' | 'step' | 'scrub'>('jump')
  const run = useRef<'jump' | 'step' | 'scrub'>('jump') // how the last reported move was made
  // A preview gets a history entry of its own (same address), so Back closes it as it would a sheet on a phone.
  const previewEntry = useRef(false)
  const closeFromHistory = useRef<() => void>(() => {})
  const step = (to: number, visible = false) => {
    navKind.current = 'step'
    if (visible) goVisible(to)
    else go(to)
  }

  const jumpTo = (what: 'mistake' | 'keyMoment', dir: 1 | -1) => {
    const target = what === 'mistake' ? nextError(nav, ply, dir) : nextKeyMoment(nav, ply, dir)
    if (target) go(target.ply)
    else announce(nothingLeftMessage(what, dir, ply, skeleton))
  }

  const onToggleOverview = () => {
    if (ply === 0) {
      // At the start the overview is already open: closing it is starting the review.
      if (startInfo) go(startInfo.ply)
      return
    }
    announce(overview ? announceMove(skeleton, moves, ply) : announceOverview(skeleton, ply))
    toggleOverview()
  }

  // --- previews: starting, announcing and leaving ----------------------------

  const playFromText = useCallback(
    (line: ResolvedLine, index: number, el: HTMLElement) => {
      if (touch) showStage(reducedMotion, true)
      playLine(line, index, { el, scrollY: window.scrollY })
    },
    [playLine, touch, reducedMotion],
  )

  const started = useRef(false)
  useEffect(() => {
    if (started.current || !initialPreview) return
    started.current = true
    playLine(initialPreview.line, initialPreview.index)
  }, [initialPreview, playLine])

  // Where to put the reader back when a preview ends (set by `leavePreview`).
  const restore = useRef<PreviewOrigin | null | undefined>(undefined)
  const closePreview = () => {
    if (!preview) return
    announce(announceExit(skeleton, ply))
    restore.current = exitPreview()
  }
  closeFromHistory.current = closePreview
  // "Back to game" and Esc close the preview the way Back does, taking its history entry with it.
  const leavePreview = () => {
    if (!preview) return
    if (previewEntry.current) {
      window.history.back() // the popstate closes the preview
      return
    }
    closePreview()
  }
  useEffect(() => {
    if (preview || restore.current === undefined) return
    const from = restore.current
    restore.current = undefined
    if (touch && from?.scrollY !== undefined) window.scrollTo({ top: from.scrollY, behavior: reducedMotion ? 'auto' : 'smooth' })
    const link = from?.el
    const target = link?.isConnected ? link : document.querySelector<HTMLElement>('[data-ply][aria-current="true"]')
    target?.focus({ preventScroll: true })
  }, [preview, touch, reducedMotion])

  // A preview announces where it got to; stepping it by hand announces each step.
  const lastPreview = useRef<{ key: string; index: number; target: number } | null>(null)
  useEffect(() => {
    const before = lastPreview.current
    if (!preview) {
      lastPreview.current = null
      return
    }
    const key = `${preview.line.startFen}:${preview.line.steps.map(s => s.uci).join(',')}`
    lastPreview.current = { key, index: preview.index, target: preview.target }
    if (preview.index !== preview.target) return // still playing
    const label = lineLabel(preview.line, anchorIsError(skeleton, moves, preview.line.anchor))
    // A move played on the board extends the reader's line: only that move is announced.
    const extended = !!before && before.key !== key && preview.line.kind === 'explore' && before.key.startsWith(`${preview.line.startFen}:`)
    if (extended) announce(announcePreviewStep(preview.line, preview.index))
    else if (!before || before.key !== key || before.index !== before.target) announce(announcePreview(label, preview.line, preview.index))
    else if (before.index !== preview.index) announce(announcePreviewStep(preview.line, preview.index))
  }, [preview, announce, skeleton, moves])

  // --- keyboard ---------------------------------------------------------------

  const flipBoard = () => flip()
  const handlers: Record<string, KeyHandler> = {
    ArrowLeft: () => {
      if (preview) stepPreview(-1)
      else if (ply > 0) step(ply - 1)
      else return false
    },
    ArrowRight: () => {
      if (preview) stepPreview(1)
      else if (ply < total) step(ply + 1)
      else return false
    },
    Home: () => (preview ? previewEdge('start') : go(0)),
    End: () => (preview ? previewEdge('end') : go(total)),
    Escape: () => {
      if (!preview) return false
      leavePreview()
    },
    n: () => jumpTo('mistake', 1),
    N: () => jumpTo('mistake', -1),
    ']': () => jumpTo('keyMoment', 1),
    '[': () => jumpTo('keyMoment', -1),
    f: flipBoard,
    F: flipBoard,
    a: toggleArrows,
    A: toggleArrows,
    p: togglePlans,
    P: togglePlans,
    '?': () => setSheetOpen(true),
  }
  const practiceHandlers: Record<string, KeyHandler> = {
    Escape: () => stopPractice(),
    f: flipBoard,
    F: flipBoard,
    '?': () => setSheetOpen(true),
  }
  useKeyboard(practice ? practiceHandlers : handlers, { enabled: !sheetOpen && !waiting, singleKeys, workspaceFixed: !touch })

  const onSingleKeys = (on: boolean) => {
    setSingleKeys(on)
    saveShortcuts(on)
  }

  // --- the URL and the live region ---------------------------------------------


  // The reader moved: tell the app, which writes the hash. A move made while a preview had its own entry takes that
  // entry's place, so Back does not land on the closed preview.
  useEffect(() => {
    const kind = navKind.current
    navKind.current = 'jump'
    if (ply === routePly && overviewOpen === routeOverview) return
    const continuing = kind !== 'jump' && run.current === kind
    run.current = kind
    const mode = previewEntry.current || continuing ? 'replace' : 'push'
    previewEntry.current = false
    onPosition(ply, overviewOpen, mode)
    // Only the reader's own moves are reported; the route catching up is not a move.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ply, overviewOpen])

  // Back or Forward changed the route: go where it says.
  useEffect(() => {
    if (routePly === ply && routeOverview === overviewOpen) return
    run.current = 'jump' // after Back or Forward, the next arrow step starts a new run
    goToPosition(routePly, routeOverview)
    announce(routeOverview || routePly === 0 ? announceOverview(skeleton, routePly) : announceMove(skeleton, moves, routePly))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routePly, routeOverview])

  const previewOpen = !!preview
  useEffect(() => {
    if (previewOpen && !previewEntry.current) {
      run.current = 'jump'
      window.history.pushState({ ...(window.history.state ?? {}), preview: true }, '', window.location.href)
      previewEntry.current = true
    } else if (!previewOpen && previewEntry.current) {
      // Closed without Back and without moving (a link to the move already shown): the entry stays, as a plain one.
      previewEntry.current = false
      const { preview: _closed, ...state } = window.history.state ?? {}
      window.history.replaceState(state, '', window.location.href)
    }
  }, [previewOpen])

  // Back while a preview is open closes it.
  useEffect(() => {
    const onPop = (event: PopStateEvent) => {
      if (!previewEntry.current || (event.state as { preview?: boolean } | null)?.preview) return
      previewEntry.current = false
      closeFromHistory.current()
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const previousStatus = useRef(game.status)
  useEffect(() => {
    if (previousStatus.current !== 'done' && game.status === 'done' && game.origin === 'live') announce(ANNOUNCE_FINISHED)
    previousStatus.current = game.status
  }, [game.status, game.origin, announce])

  // --- the stage ----------------------------------------------------------------

  // A move of the reader's own line, once explained, gets the game's arrows and class badge (the line's next-move
  // arrow takes over when the line goes on).
  const explored = useExplore(preview, game.perspective)
  const [exploreText, setExploreText] = useState(loadExploreText)
  const toggleExploreText = () => {
    setExploreText(!exploreText)
    saveExploreText(!exploreText)
  }
  const exploredMove = explored?.status === 'ready' ? explored.move : undefined

  // Practice: the explainer's verdict on a move it was asked to check, and a wrong move going back off the board.
  useEffect(() => {
    if (!practice || practice.status.kind !== 'checking' || !explored || explored.status === 'loading') return
    const after = explored.status === 'ready' ? checked(practice, explored.move) : uncheckable(practice)
    setPractice(after)
    if (after.status.kind === 'solved') announce(`${after.status.tried.ref}: found it.`)
    else if (after.status.kind === 'trying' && after.status.note?.kind === 'worse') announce(`${after.status.note.ref} ${after.status.note.sentence}. Try another move.`)
    else announce(explored.status === 'error' ? explored.message : '')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [explored, practice])
  useEffect(() => {
    if (!practice || practice.status.kind !== 'trying' || !preview) return
    const timer = window.setTimeout(() => exitPreview(), practice.status.note ? 900 : 0)
    return () => window.clearTimeout(timer)
  }, [practice, preview, exitPreview])
  const hideShapes = !!practice && !practice.done && (practice.status.kind === 'trying' || practice.status.kind === 'checking')
  const shapes = useMemo(() => {
    if (hideShapes) return []
    const squares = pointed ?? []
    const line = boardShapes({ move: preview ? undefined : move, preview: active, arrowsOn, plansOn, squares })
    if (!exploredMove || !preview) return line
    const goesOn = preview.index < preview.line.steps.length - 1
    const own = boardShapes({ move: exploredMove, arrowsOn: arrowsOn && !goesOn, plansOn: plansOn && !goesOn })
    return [...line.filter(s => !s.customSvg), ...own]
  }, [move, preview, active, arrowsOn, plansOn, pointed, exploredMove, hideShapes])
  // Trying a move: the side to move may play any legal move on the board. The game's own next move steps the game;
  // any other starts (or continues) the reader's own line, which "Back to game" leaves like any other preview.
  const dests = useMemo(() => (view.end ? new Map() : legalDests(view.fen)), [view.fen, view.end])
  const onBoardMove = (orig: Key, dest: Key) => {
    if (practice) {
      const puzzle = practice.puzzles[practice.at]
      const attempt = attemptOf(puzzle, boardMoveToUci(view.fen, orig, dest))
      if (!attempt || practice.done || practice.status.kind !== 'trying' || preview) return
      const after = tryMove(practice, attempt)
      setPractice(after)
      const kind = after.status.kind === 'checking' ? 'explore' : after.status.kind === 'solved' ? 'better' : 'game'
      showAttempt(puzzle, attempt, kind)
      announce(after.status.kind === 'solved' ? `${attempt.ref}: found it.` : after.status.kind === 'checking' ? `Checking ${attempt.ref}.` : `${attempt.ref} is the game move. Try another.`)
      return
    }
    const result = playOnBoard(skeleton, ply, preview, boardMoveToUci(view.fen, orig, dest))
    if (result.kind === 'game') go(result.ply)
    else if (result.kind === 'line') showLine(result.line, result.index) // announced by the preview effect above
  }
  const practiceLocked = !!practice && (practice.done || practice.status.kind !== 'trying' || !!preview)
  const movable = waiting || total === 0 || practiceLocked ? undefined : { dests, onMove: onBoardMove }

  // Practice shows each position from the side to move.
  const boardOrientation = practice ? practice.puzzles[practice.at].color : orientation
  const plates = platesFor({ headers, report, view, orientation: boardOrientation })
  const evalBar = exploredMove
    ? { ...evalBarData([exploredMove], 1), evalText: evalAfter(exploredMove) }
    : evalFor(moves, ply, view, !!preview)

  const controls: ControlsProps = {
    atStart: ply === 0,
    atEnd: ply >= total,
    onFirst: () => go(0),
    onPrev: () => step(ply - 1),
    onNext: () => step(ply + 1),
    onLast: () => go(total),
    nextMistake: next.kind === 'overview' ? null : { ref: next.target.ref, ply: next.target.ply, kind: next.kind },
    onNextMistake: () => next.kind !== 'overview' && go(next.target.ply),
    arrowsOn,
    onToggleArrows: toggleArrows,
    plansOn,
    onTogglePlans: togglePlans,
    onFlip: flipBoard,
    hideNextMistake: ply === 0 || !!practice,
  }

  // A move of the game on the board (played from the overview's text, say): the strip offers its explanation.
  const stepPly = preview ? gamePlyOfStep(preview.line, preview.index, skeleton) : null
  const openMove =
    stepPly !== null && (overview || stepPly !== ply)
      ? { label: refWithSymbol(moves[stepPly - 1] ?? skeleton[stepPly - 1]), onOpen: () => goVisible(stepPly) }
      : null

  const strip: PreviewStripProps | null = practice || !preview ? null : {
    label: lineLabel(preview.line, anchorIsError(skeleton, moves, preview.line.anchor)),
    startPly: preview.line.startPly,
    steps: preview.line.steps,
    index: preview.index,
    onStep: stepPreview,
    onJump: previewTo,
    onBack: leavePreview,
    showArrows: true,
    openMove,
  }

  // --- the panel -----------------------------------------------------------------

  const rail = railItems(nav)
  const analysing = analysingPly(game)
  const railProps: KeyMomentRailProps | null = overview || practice
    ? null
    : {
        items: rail.items.map(item => ({ ply: item.ply, ref: item.ref, cls: item.cls as Classification })),
        currentPly: ply,
        anchorPly: preview ? ply : null,
        title: rail.title,
        pending: analysing ? { ref: skeleton[analysing - 1].ref } : undefined,
        onSelect: touch ? goVisible : go,
      }

  const moveNav: MoveNavProps = {
    skeleton,
    moves,
    ply,
    anchorPly: preview ? ply : null,
    keyPlies: moveKeyPlies,
    frontier: game.analysed,
    analysingPly: analysing,
    onSelect: go,
  }

  const notice: StreamNoticeProps | null =
    game.status === 'error' && dismissedAt !== game.finishedAt
      ? {
          kind: game.errorKind === 'connection' ? 'lost' : 'error',
          message: game.error,
          analysed: game.analysed,
          onAgain,
          onDismiss: () => setDismissedAt(game.finishedAt),
        }
      : null

  const onLatest = game.analysed > 0 ? () => go(game.analysed) : undefined

  const onJump = touch ? goVisible : go
  const onCycleClass = (side: Side, cls: Classification) => {
    const target = nextOfClass(nav, ply, side, cls)
    if (target) onJump(target.ply)
  }

  const practicePuzzle = practice ? practice.puzzles[practice.at] : null
  const card = practice && practicePuzzle ? (
    <PracticeCard
      state={practice}
      perspective={game.perspective}
      onShowAnswer={() => {
        setPractice(showAnswer(practice))
        showAttempt(practicePuzzle, practicePuzzle.best, 'better')
        announce(`The best move was ${practicePuzzle.best.ref}.`)
      }}
      onNext={() => {
        const after = nextPuzzle(practice)
        setPractice(after)
        if (!after.done) {
          practiceAt(after.puzzles[after.at])
          announce(`Practice: position ${after.at + 1} of ${after.puzzles.length}.`)
        }
      }}
      onExplain={target => {
        practicePly.current = null
        setPractice(null)
        go(target)
      }}
      onStop={stopPractice}
      onRestart={beginPractice}
    />
  ) : explored ? (
    <SideLineCard
      state={explored}
      perspective={game.perspective}
      skeleton={skeleton}
      textShown={exploreText}
      onToggleText={toggleExploreText}
      active={active}
      onPlayLine={playFromText}
    />
  ) : overview ? (
    <Overview
      report={report}
      live={report ? null : { analysedErrors: analysedErrors(nav), etaMs: etaMs(game), stopped: game.status === 'cancelled' || game.status === 'error' ? game.status : undefined }}
      headers={headers}
      context={overviewContext}
      startTarget={startInfo}
      returnTo={returnTo}
      onPlayLine={playFromText}
      onStart={() => (returnTo ? go(returnTo.ply) : startInfo && go(startInfo.ply))}
      onCycleClass={onCycleClass}
      practice={puzzles.length ? { count: puzzles.length, whose: whoseMistakes(puzzles, game.perspective), onStart: beginPractice } : null}
      active={active}
      notice={notice}
      showFooter={!touch}
      showHint={!coarse && singleKeys}
    />
  ) : (
    skeletonMove && (
      <ExplanationCard
        move={move}
        skeleton={skeletonMove}
        context={context}
        keyMoment={keyMomentPosition(nav, ply)}
        perspective={game.perspective}
        active={active}
        onPlayLine={playFromText}
        onSquares={setPointed}
        pending={pendingInfo(game, ply)}
        onLatest={onLatest}
        notice={notice}
        advice={{ settings: advice, onOpen: () => setAdviceOpen(true), ratings: report?.ratings, model: report ? modelName(report) : '' }}
      />
    )
  )

  // --- the top bar and the bottom bar ----------------------------------------------

  // "Copy link": the game itself rides in the link (shareLink.ts), open at the move shown.
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(false), 2000)
    return () => window.clearTimeout(timer)
  }, [copied])
  const copyLink = () => {
    const hash = shareHash(
      skeleton.map(m => m.san),
      headers,
      ply,
      skeleton[0]?.fen_before,
    )
    if (!hash) return
    const url = `${window.location.origin}${window.location.pathname}${hash}`
    const done = () => {
      setCopied(true)
      announce('Link copied.')
    }
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(url).then(done, () => window.prompt('Copy this link:', url))
    else window.prompt('Copy this link:', url)
  }

  const progress = progressStatus(game)
  const at = progressLabel(skeleton, game.analysed)
  const identity = gameIdentity(headers, { opening: report?.opening, eco: report?.eco })

  const barMode: MobileBarMode = preview ? 'preview' : overview ? 'overview' : 'game'
  const middle = mobileMiddle({ mode: barMode, startTarget: startInfo, returnTo, next })
  const middlePress = () => {
    switch (middle.action) {
      case 'back-to-game':
        return leavePreview()
      case 'start-review':
        return startInfo && goVisible(startInfo.ply)
      case 'back-to-move':
        return returnTo && goVisible(returnTo.ply)
      case 'next-mistake':
      case 'next-key-moment':
        return next.kind !== 'overview' && goVisible(next.target.ply)
      case 'overview':
        return goVisible(0)
    }
  }
  const lastStep = preview ? preview.line.steps.length - 1 : 0

  return (
    <div className="review" data-mode={mode}>
      <LiveRegion message={message} />
      {waiting && (
        <AnalysingOverlay
          status={game.status as 'connecting' | 'queued' | 'analysing'}
          move={at.n}
          totalMoves={at.N}
          fraction={total ? game.analysed / total : 0}
          etaMs={etaMs(game)}
          onCancel={onCancel}
        />
      )}
      <div className="contents" inert={waiting}>
        <TopBar
          variant="review"
          mode={mode}
          identity={identity}
          overview={{ pressed: overview, disabled: !report, onToggle: onToggleOverview }}
          exportState={{ disabled: !report, onExport: () => exportReport(report) }}
          share={{ disabled: total === 0 || live, copied, onCopy: copyLink }}
          live={
            progress && {
              status: progress,
              frontierMove: { number: at.n, ref: skeleton[Math.min(game.analysed, total - 1)]?.ref ?? '' },
              totalMoves: at.N,
              fraction: total ? game.analysed / total : 0,
              etaMs: etaMs(game),
              following,
              onFollow: setFollow,
              onCancel,
              onAgain,
            }
          }
          board={{ arrowsOn, onToggleArrows: toggleArrows, plansOn, onTogglePlans: togglePlans, onFlip: flipBoard }}
          onShortcuts={() => setSheetOpen(true)}
          onNewGame={onNewGame}
          onHome={onHome}
          showShortcuts={!(mode === 'mobile' && coarse)}
        />

        <main className="workspace" data-mode={mode} data-overview={overview ? '' : undefined}>
          <Stage
            view={view}
            orientation={boardOrientation}
            shapes={shapes}
            preview={preview}
            plates={plates}
            eval={evalBar}
            controls={controls}
            strip={strip}
            mode={mode}
            boardLabel={boardLabel(skeleton, ply, view, preview)}
            movable={movable}
          />

          <div className="panel" data-mode={mode}>
            <GameIndex
              className="p-index"
              skeleton={skeleton}
              moves={moves}
              ply={ply}
              keyPlies={keyPlies}
              frontier={game.analysed}
              analysingRef={analysing ? skeleton[analysing - 1].ref : undefined}
              height={mode === 'tablet' ? 96 : 88}
              onSelect={p => {
                navKind.current = 'scrub' // scrubbing the graph passes many plies
                goTo(p)
              }}
              onScrubEnd={p => announce(announceMove(skeleton, moves, p))}
              rail={touch ? null : railProps}
            />
            {mode === 'wide' && <MoveList className="p-list" {...moveNav} ending={report?.ending} />}
            {mode === 'tablet' && (
              <div className="p-list p-list-box">
                <MoveList className="absolute inset-0" {...moveNav} ending={report?.ending} />
              </div>
            )}
            {(mode === 'desktop' || mode === 'mobile') && <MoveStrip className="p-list" {...moveNav} />}
            <div className="p-card">{card}</div>
            {touch && railProps && <KeyMomentRail className="p-rail" wrap {...railProps} />}
          </div>
        </main>

        {touch && !practice && (
          <MobileBar
            mode={barMode}
            middle={{ label: middle.label, kind: middle.kind, onPress: middlePress }}
            onPrev={() => (preview ? stepPreview(-1) : step(ply - 1, true))}
            onNext={() => (preview ? stepPreview(1) : step(ply + 1, true))}
            prevDisabled={preview ? preview.index < 0 : ply === 0}
            nextDisabled={preview ? preview.index >= lastStep : ply >= total}
          />
        )}
      </div>

      <ShortcutSheet open={sheetOpen} onClose={() => setSheetOpen(false)} singleKeys={singleKeys} onSingleKeys={onSingleKeys} homeEnd={!touch} />
      <AdviceSheet
        open={adviceOpen}
        onClose={() => setAdviceOpen(false)}
        settings={advice}
        onChange={changeAdvice}
        perspective={game.perspective}
        levels={adviceLevels}
      />
    </div>
  )
}
