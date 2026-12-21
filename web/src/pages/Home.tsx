import { useEffect, useState, type ReactNode } from 'react'

import { ClassicsBand } from '../components/home/ClassicsBand'
import { HowItReads } from '../components/home/HowItReads'
import { RecentGames } from '../components/home/RecentGames'
import { Specimen, type SpecimenTarget } from '../components/home/Specimen'
import { StartCard } from '../components/home/StartCard'
import { Footer } from '../components/Footer'
import type { AnalyseOptions } from '../lib/api'
import { fetchSamples, type SampleInfo } from '../lib/samples'
import { storageAvailable, type RecentGame } from '../lib/storage'
import type { GameReport, Perspective, ServerStatus } from '../types'
import './Home.css'

export type { SpecimenTarget }

export interface HomeProps {
  /** The top bar (variant "home"), rendered above the page. */
  topBar?: ReactNode
  /** `'checking'` until the server has answered, `null` when there is none (static hosting). */
  status: ServerStatus | null | 'checking'
  /** The analysis request is on its way and the first event has not arrived. */
  connecting: boolean
  /** The server's message for a request it refused, verbatim; '' for none. */
  error: string
  onAnalyse: (request: AnalyseOptions) => void
  onCancel: () => void
  /** A .json file that is a Chess Explainer report, with its parsed content (invalid files never get here). */
  onOpenFile: (file: File, report: GameReport) => void
  onOpenSample: (id: string, ply: number) => void
  /** A click on the Opera Game specimen: open `#/sample/opera/{ply}`, and start `preview` on mount when it is set. */
  onOpenSpecimen: (target: SpecimenTarget) => void
  onOpenRecent: (id: string) => void
  perspective: Perspective
  onPerspective: (perspective: Perspective) => void
  recent: RecentGame[]
  onRemoveRecent: (id: string) => void
  onClearRecent: () => void
  /** The classics. Omitted: Home loads `samples/index.json` itself. Empty: the classics band is hidden. */
  samples?: SampleInfo[]
  /** Omitted: Home asks the browser whether it can keep anything. */
  storageBlocked?: boolean
}

function useSamples(given: SampleInfo[] | undefined): SampleInfo[] {
  const [loaded, setLoaded] = useState<SampleInfo[]>([])
  useEffect(() => {
    if (given) return
    let cancelled = false
    void fetchSamples().then(list => {
      if (!cancelled) setLoaded(list)
    })
    return () => {
      cancelled = true
    }
  }, [given])
  return given ?? loaded
}

/** The start screen (spec §6.7): the pitch with a real explanation, the start card, the classics, recent games,
 * how it reads, and the foot. The bands alternate white, forest, white, cream, white.
 *
 * The in-page sections have the ids `classics`, `recent` and `how-it-reads` (scroll margin included). Hash routes own
 * `location.hash`, so the top bar's "Classics · Recent games · How it reads" links must scroll to them
 * (`document.getElementById(id)?.scrollIntoView()`) instead of pointing at `#id`. */
export function Home({
  topBar,
  status,
  connecting,
  error,
  onAnalyse,
  onCancel,
  onOpenFile,
  onOpenSample,
  onOpenSpecimen,
  onOpenRecent,
  perspective,
  onPerspective,
  recent,
  onRemoveRecent,
  onClearRecent,
  samples,
  storageBlocked,
}: HomeProps) {
  const classics = useSamples(samples)
  const [blocked] = useState(() => storageBlocked ?? !storageAvailable())
  const version = status && status !== 'checking' ? status.version : undefined
  const hosted = !!status && status !== 'checking' && !!status.hosted
  const maia3 = !!status && status !== 'checking' && status.human_model === 'maia3'

  return (
    <>
      {topBar}
      <main className="home-wrap">
        <div className="home-hero">
          <p className="hero-kicker text-micro text-muted uppercase">GAME REVIEW, IN PLAIN ENGLISH</p>
          <h1 className="hero-title text-[40px]/11 font-medium tracking-[-0.015em] text-ink md:text-display-xl">Every move you played, explained.</h1>
          <div className="hero-card">
            <StartCard
              status={status}
              connecting={connecting}
              error={error}
              onAnalyse={onAnalyse}
              onCancel={onCancel}
              onOpenFile={onOpenFile}
              perspective={perspective}
              onPerspective={onPerspective}
            />
          </div>
          <p className="hero-lede max-w-[30em] text-[18px] leading-7 text-pretty text-body md:text-[20px] md:leading-[30px]">
            Paste a game. Stockfish checks every position, then Chess Explainer writes what each move does, what it threatens and what was better. Every move
            in the text plays on the board.
          </p>
          <Specimen onOpen={onOpenSpecimen} className="hero-specimen" />
        </div>

        {classics.length > 0 && <ClassicsBand samples={classics} onOpenSample={onOpenSample} />}
        <RecentGames games={recent} onOpen={onOpenRecent} onRemove={onRemoveRecent} onClear={onClearRecent} storageBlocked={blocked} hosted={hosted} />
        <HowItReads />
      </main>
      <Footer version={version} hosted={hosted} maia3={maia3} />
    </>
  )
}
