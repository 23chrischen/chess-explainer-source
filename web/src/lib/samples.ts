import type { Classification, GameReport } from '../types'
import { asReport } from './game'
import { shortPlayerName } from './format'

export type SampleTone = 'peach' | 'mint' | 'yellow' | 'cream'

export interface SampleInfo {
  id: string
  title: string
  place: string
  blurb: string
  white: string
  black: string
  result: string
  moves: number
  opening: string | null
  feature: {
    ply: number
    ref: string
    fen: string
    lastMove: [string, string]
    classification: Classification
    /** The move's own one-line explanation, for the classic card. */
    short?: string
    /** The engine symbol that follows the ref: "!!". */
    symbol?: string
    /** Card background; the card falls back to the blurb and a neutral tone without these. */
    tone?: SampleTone
  }
}

export async function fetchSamples(): Promise<SampleInfo[]> {
  try {
    const res = await fetch('samples/index.json')
    const data: unknown = res.ok ? await res.json() : []
    return Array.isArray(data) ? (data as SampleInfo[]) : []
  } catch {
    return []
  }
}

export async function fetchSample(id: string): Promise<GameReport | null> {
  if (!/^[a-z0-9-]+$/.test(id)) return null
  try {
    const res = await fetch(`samples/${id}.json`)
    return res.ok ? asReport(await res.json()) : null
  } catch {
    return null
  }
}

/** "Morphy – Duke Karl · Paris 1858" for a classic card. */
export function sampleSubtitle(sample: Pick<SampleInfo, 'white' | 'black' | 'place'>): string {
  const players = `${shortPlayerName(sample.white)} – ${shortPlayerName(sample.black)}`
  const place = sample.place.replace(/,\s*(\d{4})$/, ' $1')
  return place ? `${players} · ${place}` : players
}

/** "10.Nxb5!!": the featured move as the card quotes it. */
export function sampleFeatureRef(feature: Pick<SampleInfo['feature'], 'ref' | 'symbol'>): string {
  return feature.ref + (feature.symbol ?? '')
}
