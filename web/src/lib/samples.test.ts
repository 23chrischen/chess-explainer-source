/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import type { GameReport } from '../types'
import { sampleFeatureRef, sampleSubtitle, type SampleInfo } from './samples'

const read = <T>(name: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../../public/samples/${name}.json`, import.meta.url)), 'utf8')) as T
const index = read<SampleInfo[]>('index')

describe('public/samples/index.json', () => {
  it('lists the four classics with their tones', () => {
    expect(index.map(s => [s.id, s.feature.tone])).toEqual([
      ['opera', 'peach'],
      ['immortal', 'mint'],
      ['evergreen', 'yellow'],
      ['century', 'cream'],
    ])
  })

  it('quotes each featured move from its report', () => {
    for (const sample of index) {
      const report = read<GameReport>(sample.id)
      const move = report.moves[sample.feature.ply - 1]
      expect(sample.moves).toBe(report.moves.length)
      expect(sample.feature.ref).toBe(move.ref)
      expect(sample.feature.fen).toBe(move.fen_after)
      expect(sample.feature.lastMove).toEqual([move.uci.slice(0, 2), move.uci.slice(2, 4)])
      expect(sample.feature.classification).toBe(move.classification)
      expect(sample.feature.short).toBe(move.short)
      expect(sample.feature.short).not.toBe('')
      expect(sample.feature.symbol).toBe(move.symbol)
      expect(sample.white).toBe(report.headers.White)
      expect(sample.black).toBe(report.headers.Black)
      expect(sample.result).toBe(report.headers.Result)
      expect(sample.opening).toBe(report.opening)
    }
  })
})

describe('card text', () => {
  it('writes the subtitle with short names and no comma before the year', () => {
    expect(sampleSubtitle(index[0])).toBe('Morphy – Duke Karl · Paris 1858')
    expect(sampleSubtitle(index[1])).toBe('Anderssen – Kieseritzky · London 1851')
    expect(sampleSubtitle({ white: 'A B', black: 'C D', place: '' })).toBe('B – D')
  })

  it('quotes the featured move with its symbol', () => {
    expect(sampleFeatureRef(index[0].feature)).toBe('10.Nxb5!!')
    expect(sampleFeatureRef(index[1].feature)).toBe('23.Be7#')
    expect(sampleFeatureRef({ ref: '1.e4' })).toBe('1.e4')
  })
})
