import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'

import { Footer } from './components/Footer'
import { LoadError } from './components/review/LoadError'
import { TopBar } from './components/TopBar'
import { Dialog } from './components/ui/Dialog'
import { ANALYSIS, AnalyseError, analyse, fetchStatus, isAbort, type AnalyseOptions } from './lib/api'
import { gameIdentity } from './lib/format'
import { gameReducer, isLive, type GameOrigin, type GameState } from './lib/game'
import {
  FILE_ROUTE,
  formatRoute,
  HOME,
  isRestorable,
  LIVE_ROUTE,
  parseRoute,
  recentRoute,
  sampleRoute,
  withPly,
  type Route,
} from './lib/route'
import { localSkeleton } from './lib/skeleton'
import { fetchSample } from './lib/samples'
import { readShareHash, sharedPgn } from './lib/shareLink'
import { simulateAnalysis, parseSimulateParams } from './lib/simulate'
import { analysisKey, clearRecent, findAnalysis, gameId, loadPerspective, loadRecent, removeRecent, saveRecent, savePerspective, type RecentGame } from './lib/storage'
import { Home, type SpecimenTarget } from './pages/Home'
import { Review } from './pages/Review'
import type { GameReport, Perspective, ServerStatus } from './types'

/** A line to start playing on the Review's first render (a click on a move of the Home specimen). */
type PendingPreview = SpecimenTarget['preview'] | null

const TITLE = 'Chess Explainer'

/** Does the game on screen belong to this route? A sample or saved game's route is the game it names; a game that was
 * just analysed or opened from a file has the address of its saved copy (`savedId`). */
function showsRoute(route: Route, game: GameState | null, savedId: string): boolean {
  if (route.view !== 'review' || !game) return false
  switch (route.source) {
    case 'sample':
      return game.origin === 'sample' && game.sampleId === route.id
    case 'recent':
      return (game.origin === 'recent' && game.sampleId === route.id) || (!!savedId && savedId === route.id)
    case 'file':
      return game.origin === 'file'
    case 'live':
      return game.origin === 'live' && game.skeleton.length > 0
    case 'shared':
      return false // it is opened as a saved game or an analysis, at their own addresses
  }
}

/** The app: hash routing, the game, and the analysis stream (spec §7.1). It owns what outlives a screen: the game
 * state, the server status, the saved games; Home and Review are told what to show and what to call. */
export default function App() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash))
  const [game, dispatch] = useReducer(gameReducer, null)
  const [status, setStatus] = useState<ServerStatus | null | 'checking'>('checking')
  const [perspective, setPerspective] = useState<Perspective>(loadPerspective)
  const [recent, setRecent] = useState<RecentGame[]>(loadRecent)
  const [leaveOpen, setLeaveOpen] = useState(false)
  const [failed, setFailed] = useState('') // the hash of a route whose game could not be opened
  const abort = useRef<AbortController | null>(null)
  const pendingPreview = useRef<PendingPreview>(null)
  const started = useRef(false)
  const sharedOpened = useRef('') // the shared link already being opened

  // --- the server -----------------------------------------------------------

  useEffect(() => {
    const controller = new AbortController()
    void fetchStatus(controller.signal).then(result => {
      if (!controller.signal.aborted) setStatus(result)
    })
    return () => controller.abort()
  }, [])

  // --- routing --------------------------------------------------------------

  const navigate = useCallback((next: Route, options: { replace?: boolean; preview?: PendingPreview } = {}) => {
    const hash = formatRoute(next)
    if (window.location.hash !== hash) {
      if (options.replace) window.history.replaceState(null, '', hash)
      else window.history.pushState(null, '', hash)
    }
    pendingPreview.current = options.preview ?? null
    setFailed('')
    setRoute(next)
  }, [])

  // Back, Forward and links with a hash (the classics' cards) change the hash without going through `navigate`.
  useEffect(() => {
    const onHash = () => {
      sharedOpened.current = '' // a shared link opened again is opened again
      pendingPreview.current = null
      setFailed('')
      setRoute(parseRoute(window.location.hash))
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // --- the analysis ---------------------------------------------------------

  const cancelAnalysis = useCallback(() => {
    abort.current?.abort()
    abort.current = null
    dispatch({ type: 'cancel', now: Date.now() })
  }, [])

  /** `replace`: the screen it starts from is not kept in the history (a shared link). `landAt`: the ply to show once
   * the analysis is done. `fresh`: analyse even when this browser has the same analysis saved ("Analyse again"). */
  const startAnalysis = useCallback(
    (request: AnalyseOptions, options: { replace?: boolean; landAt?: number; fresh?: boolean } = {}) => {
      // Read the pasted game here so the overview opens now; the server's `start` follows and confirms it.
      const local = parseSimulateParams(window.location.search) ? null : localSkeleton(request.pgn, request.game ?? 1)
      // The same game asked for the same way was analysed here before: open that copy instead of analysing it again.
      const key = local ? analysisKey(local, request, ANALYSIS) : ''
      const saved = key && !options.fresh ? findAnalysis(key) : undefined
      if (saved) {
        saveRecent(saved.report, saved.perspective ?? null, saved.key) // back to the top of Recent
        setRecent(loadRecent())
        navigate(recentRoute(saved.id, options.landAt), { replace: options.replace })
        return
      }
      abort.current?.abort()
      const controller = new AbortController()
      abort.current = controller
      dispatch({ type: 'connect', request, now: Date.now(), local })
      let routed = false
      let confirmed = false
      if (local) {
        routed = true
        navigate(LIVE_ROUTE, { replace: options.replace })
      }
      const onEvent: Parameters<typeof analyse>[1] = event => {
        if (controller.signal.aborted) return
        dispatch({ type: 'event', event, now: Date.now() })
        if (event.type === 'start') confirmed = true
        if (event.type === 'start' && !routed) {
          routed = true
          navigate(LIVE_ROUTE, { replace: options.replace })
        }
        if (event.type === 'report') {
          // Saved, the game gets an address that survives a reload; the analysis screen gives way to it.
          const saveKey = key || analysisKey(event.report, request, ANALYSIS)
          if (saveRecent(event.report, request.perspective ?? null, saveKey)) navigate(recentRoute(gameId(event.report), options.landAt), { replace: true })
          setRecent(loadRecent())
        }
      }

      const simulate = parseSimulateParams(window.location.search)
      const run = simulate
        ? fetchSample(simulate.id).then(report => {
            if (!report) throw new AnalyseError(`There is no sample called "${simulate.id}" to simulate.`)
            return simulateAnalysis(report, onEvent, controller.signal, simulate.options)
          })
        : analyse(request, onEvent, controller.signal)

      run.catch((err: unknown) => {
        if (controller.signal.aborted || isAbort(err)) return
        const kind = err instanceof AnalyseError ? err.kind : 'connection'
        const message = err instanceof Error ? err.message : 'The analysis failed.'
        dispatch({ type: 'fail', message, kind, now: Date.now() })
        // Turned away before the game was confirmed: back to the paste screen, which shows why.
        if (routed && !confirmed) navigate(HOME, { replace: true })
      })
    },
    [navigate],
  )

  // ?simulate=opera replays a sample as a live analysis, for trying the streaming screens without the engine.
  useEffect(() => {
    if (started.current || !parseSimulateParams(window.location.search)) return
    started.current = true
    startAnalysis({ pgn: '', perspective: loadPerspective() })
  }, [startAnalysis])

  const analyseAgain = useCallback(() => {
    if (game?.request) startAnalysis(game.request, { fresh: true })
  }, [game?.request, startAnalysis])

  // Leaving a running analysis stops it, whichever way the reader left (the brand, New game, Back, a link).
  // A shared link waits on this route too until its analysis has a skeleton.
  const onLiveRoute = route.view === 'review' && (route.source === 'live' || route.source === 'shared')
  const running = !!game && isLive(game)
  const hasStarted = !!game && game.skeleton.length > 0
  useEffect(() => {
    if (running && !onLiveRoute && (hasStarted || route.view !== 'home')) cancelAnalysis()
  }, [running, onLiveRoute, hasStarted, route.view, cancelAnalysis])

  // --- opening games --------------------------------------------------------

  const routeKey = route.view === 'review' ? `${route.source}/${route.id ?? ''}` : ''
  const routeSource = route.view === 'review' ? route.source : undefined
  const routeId = route.view === 'review' ? route.id : undefined
  const savedId = useMemo(() => (game?.report && game.origin !== 'sample' ? gameId(game.report) : ''), [game?.report, game?.origin])
  const showing = showsRoute(route, game, savedId)
  // "Analyse again" starts over on the live route: the old skeleton is gone and the new one is not here yet.
  const restarting = onLiveRoute && !showing && !!game && game.origin === 'live' && isLive(game)
  const hash = formatRoute(route)
  useEffect(() => {
    if (!routeSource || showing || restarting) return undefined
    if (routeSource === 'shared') {
      // A link with the game in it: open the saved copy if this browser has one, otherwise analyse it. Either way
      // the link's own address gives way, so Back does not land on it and start again.
      if (sharedOpened.current === hash) return undefined
      sharedOpened.current = hash
      const shared = readShareHash(window.location.hash)
      if (!shared) {
        setFailed(hash)
        return undefined
      }
      const key = shared.ucis.join(' ')
      const saved = loadRecent().find(g => g.report.moves.map(m => m.uci).join(' ') === key)
      if (saved) navigate(recentRoute(saved.id, shared.ply), { replace: true })
      else startAnalysis({ pgn: sharedPgn(shared), perspective: null }, { replace: true, landAt: shared.ply })
      return undefined
    }
    if (routeSource === 'live' || routeSource === 'file') {
      // Neither can be opened again after a reload or Back: there is no game to show.
      navigate(HOME, { replace: true })
      return undefined
    }
    if (!routeId) return undefined
    if (routeSource === 'recent') {
      const saved = loadRecent().find(g => g.id === routeId)
      if (saved?.report.moves.length) dispatch({ type: 'open', report: saved.report, origin: 'recent', sampleId: routeId, perspective: saved.perspective ?? null })
      else setFailed(hash)
      return undefined
    }
    let cancelled = false
    void fetchSample(routeId).then(report => {
      if (cancelled) return
      if (report?.moves.length) dispatch({ type: 'open', report, origin: 'sample', sampleId: routeId, perspective })
      else setFailed(hash)
    })
    return () => {
      cancelled = true
    }
    // `perspective` is read once, when the classic opens; it cannot change on the Review route.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeKey, showing, restarting, hash, navigate, startAnalysis])

  const openReport = useCallback(
    (report: GameReport, origin: Exclude<GameOrigin, 'live'>) => {
      dispatch({ type: 'open', report, origin, perspective })
      navigate(FILE_ROUTE)
    },
    [navigate, perspective],
  )

  const onOpenFile = useCallback(
    (_file: File, report: GameReport) => {
      openReport(report, 'file')
      if (report.moves.length) {
        // Saved, it opens at its own address (a reload or Back finds it again); otherwise at #/report.
        if (saveRecent(report, perspective)) navigate(recentRoute(gameId(report)), { replace: true })
        setRecent(loadRecent())
      } else {
        setFailed(formatRoute(FILE_ROUTE)) // a report without moves has nothing to review
      }
    },
    [openReport, perspective, navigate],
  )

  const onPerspective = useCallback((next: Perspective) => {
    setPerspective(next)
    savePerspective(next)
  }, [])

  // --- leaving --------------------------------------------------------------

  const goHome = useCallback(() => navigate(HOME), [navigate])
  const requestLeave = useCallback(() => {
    if (game && isLive(game)) setLeaveOpen(true)
    else goHome()
  }, [game, goHome])
  const confirmLeave = useCallback(() => {
    setLeaveOpen(false)
    cancelAnalysis()
    goHome()
  }, [cancelAnalysis, goHome])

  // The reader moved: a jump is a new history entry, a step with the arrows replaces the current one.
  const onPosition = useCallback(
    (ply: number, overview: boolean, mode: 'push' | 'replace') => {
      if (!isRestorable(route)) return
      const next = withPly(route, ply, overview)
      const hash = formatRoute(next)
      if (window.location.hash !== hash) {
        if (mode === 'push') window.history.pushState(null, '', hash)
        else window.history.replaceState(window.history.state, '', hash)
      }
      setRoute(next)
    },
    [route],
  )

  // --- the document title ---------------------------------------------------

  const titled = route.view === 'review' && showing && game ? gameIdentity(game.headers).players : ''
  useEffect(() => {
    document.title = titled ? `${titled} · ${TITLE}` : TITLE
  }, [titled])

  // --- what to show ---------------------------------------------------------

  const leaveDialog = (
    <Dialog open={leaveOpen} onClose={() => setLeaveOpen(false)} labelledBy="leave-title" initialFocus="[data-autofocus]" className="px-5 py-6 md:max-w-[480px] md:p-8">
      <h2 id="leave-title" className="text-title-lg text-ink">
        Stop the analysis?
      </h2>
      <p className="mt-2 text-reading text-body text-pretty">Leaving cancels it. The moves analysed so far are not saved.</p>
      <div className="mt-6 flex flex-wrap gap-3">
        <button type="button" className="btn btn-primary" onClick={confirmLeave}>
          Stop and leave
        </button>
        <button type="button" className="btn btn-secondary" data-autofocus="" onClick={() => setLeaveOpen(false)}>
          Keep analysing
        </button>
      </div>
    </Dialog>
  )

  if (route.view === 'home') {
    const starting = !!game && game.origin === 'live' && game.skeleton.length === 0
    return (
      <>
        <Home
          topBar={<TopBar variant="home" status={status} />}
          status={status}
          connecting={starting && isLive(game)}
          error={starting && game.status === 'error' ? game.error : ''}
          onAnalyse={startAnalysis}
          onCancel={cancelAnalysis}
          onOpenFile={onOpenFile}
          onOpenSample={(id, ply) => navigate(sampleRoute(id, ply))}
          onOpenSpecimen={target => navigate(sampleRoute('opera', target.ply), { preview: target.preview })}
          onOpenRecent={id => navigate(recentRoute(id))}
          perspective={perspective}
          onPerspective={onPerspective}
          recent={recent}
          onRemoveRecent={id => {
            removeRecent(id)
            setRecent(loadRecent())
          }}
          onClearRecent={() => {
            clearRecent()
            setRecent([])
          }}
        />
        {leaveDialog}
      </>
    )
  }

  if (showing && game && failed !== hash) {
    return (
      <>
        <Review
          key={`${game.origin}/${game.sampleId ?? game.runId}`}
          game={game}
          routePly={route.ply}
          routeOverview={route.overview}
          initialPreview={pendingPreview.current}
          onPosition={onPosition}
          onNewGame={requestLeave}
          onHome={requestLeave}
          onCancel={cancelAnalysis}
          onAgain={analyseAgain}
        />
        {leaveDialog}
      </>
    )
  }

  // A game that is on its way (a classic loading, an analysis restarting) or that cannot be opened.
  return (
    <>
      <TopBar variant="home" status={status} />
      <main>
        {failed === hash ? (
          <LoadError onHome={goHome} />
        ) : (
          <p role="status" className="px-4 py-16 text-center text-ui text-muted">
            {restarting ? 'Starting the analysis…' : 'Opening the game…'}
          </p>
        )}
      </main>
      <Footer />
      {leaveDialog}
    </>
  )
}
