import { useId, type MouseEvent } from 'react'

import type { Key } from '@lichess-org/chessground/types'

import { sampleFeatureRef, type SampleInfo, type SampleTone } from '../../lib/samples'
import { Badge } from '../Badge'
import { MiniBoard } from '../MiniBoard'
import './ClassicsBand.css'

const TITLES = /^(Duke|Count|Lord|Sir|Dr\.?|Prince|Baron)$/i

/** "Fischer" from "Robert James Fischer"; a title stays with its name ("Duke Karl"). */
function surname(name: string): string {
  const first = name.split('/')[0].trim()
  const words = first.split(/\s+/)
  return TITLES.test(words[0]) ? first : words[words.length - 1]
}

/** "Morphy – Duke Karl · Paris 1858" */
function subtitle(sample: Pick<SampleInfo, 'white' | 'black' | 'place'>): string {
  const players = `${surname(sample.white)} – ${surname(sample.black)}`
  const place = sample.place.replace(/,\s*(\d{4})$/, ' $1')
  return place ? `${players} · ${place}` : players
}

const TONES: Record<SampleTone, string> = { peach: 'bg-peach', mint: 'bg-mint', yellow: 'bg-yellow', cream: 'bg-cream' }

export interface ClassicsBandProps {
  samples: SampleInfo[]
  onOpenSample: (id: string, ply: number) => void
}

/** "Study the classics": the forest signature band with a card per sample game (spec §7.21). */
export function ClassicsBand({ samples, onOpenSample }: ClassicsBandProps) {
  const heading = useId()
  return (
    <section
      id="classics"
      aria-labelledby={heading}
      className="home-section on-color -mx-4 bg-forest px-6 py-8 md:mx-0 md:rounded-lg md:p-12"
    >
      <h2 id={heading} className="text-display-lg text-white">
        Study the classics
      </h2>
      <p className="mt-2 max-w-reading text-[16px] leading-6 text-mint">
        Four famous games, already analysed. Open one to see how the explanations read on a game you know.
      </p>
      <ul role="list" className="mt-10 grid grid-cols-1 items-start gap-6 md:grid-cols-2 lg:grid-cols-4">
        {samples.map(sample => (
          <li key={sample.id}>
            <ClassicCard sample={sample} onOpen={onOpenSample} />
          </li>
        ))}
      </ul>
    </section>
  )
}

function ClassicCard({ sample, onOpen }: { sample: SampleInfo; onOpen: (id: string, ply: number) => void }) {
  const ids = { title: useId(), sub: useId(), quote: useId() }
  const { feature } = sample
  const href = `#/sample/${sample.id}/${feature.ply}`
  const open = (e: MouseEvent<HTMLAnchorElement>) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return // let the browser open a tab
    e.preventDefault()
    onOpen(sample.id, feature.ply)
  }

  return (
    <a
      href={href}
      onClick={open}
      aria-labelledby={ids.title}
      aria-describedby={`${ids.sub} ${ids.quote}`}
      className={`classic-card grid gap-4 rounded-md p-4 text-ink no-underline focus-gap ${feature.tone ? TONES[feature.tone] : 'bg-surface-strong'}`}
    >
      <MiniBoard
        fen={feature.fen}
        orientation={feature.ref.includes('...') ? 'black' : 'white'}
        lastMove={feature.lastMove as [Key, Key]}
        cls={feature.classification}
      />
      <div>
        <h3 id={ids.title} className="text-title-sm text-ink">
          {sample.title}
        </h3>
        <p id={ids.sub} className="mt-1 text-ui text-muted">
          {subtitle(sample)}
        </p>
      </div>
      <div className="flex items-start gap-2.5 border-t border-ink/16 pt-3">
        <Badge cls={feature.classification} />
        <p id={ids.quote} className="min-w-0 text-ui text-ink">
          <b className="font-medium whitespace-nowrap">{sampleFeatureRef(feature)}</b> {feature.short || sample.blurb}
        </p>
      </div>
    </a>
  )
}
