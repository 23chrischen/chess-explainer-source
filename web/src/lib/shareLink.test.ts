/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import type { GameReport } from '../types'
import { packMoves, readShareHash, shareHash, sharedPgn, unpackMoves } from './shareLink'

const SAMPLES = ['opera', 'immortal', 'evergreen', 'century']
const reports = SAMPLES.map(name => ({
  name,
  report: JSON.parse(readFileSync(fileURLToPath(new URL(`../../public/samples/${name}.json`, import.meta.url)), 'utf8')) as GameReport,
}))

describe('packMoves', () => {
  it.each(reports)('round-trips $name, moves and UCI', ({ report }) => {
    const sans = report.moves.map(m => m.san)
    const packed = packMoves(sans)!
    expect(packed).toMatch(/^[A-Za-z0-9_-]+$/)
    const back = unpackMoves(packed)!
    expect(back.sans).toEqual(sans)
    expect(back.ucis).toEqual(report.moves.map(m => m.uci))
  })

  it('is short: well under two characters a move', () => {
    const century = reports.find(r => r.name === 'century')!.report
    expect(packMoves(century.moves.map(m => m.san))!.length).toBeLessThan(century.moves.length * 1.2)
  })

  it('packs promotions and castling', () => {
    const sans = ['e4', 'd5', 'exd5', 'c6', 'dxc6', 'Nf6', 'cxb7', 'Nbd7', 'bxa8=N']
    expect(unpackMoves(packMoves(sans)!)!.sans).toEqual(sans)
    const castle = ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4', 'Bc5', 'O-O']
    expect(unpackMoves(packMoves(castle)!)!.ucis.at(-1)).toBe('e1g1')
  })

  it('refuses an illegal move and garbage', () => {
    expect(packMoves(['e4', 'e4'])).toBeNull()
    expect(unpackMoves('!!')).toBeNull()
    expect(unpackMoves('AAo')).toBeNull() // claims 10 moves, carries none
  })
})

describe('shareHash and readShareHash', () => {
  it('carries the game, the ply and the players', () => {
    const opera = reports[0].report
    const hash = shareHash(opera.moves.map(m => m.san), { ...opera.headers, Date: '????.??.??' }, 17)!
    expect(hash).toMatch(/^#\/p\/[A-Za-z0-9_-]+\/17\?/)
    const game = readShareHash(hash)!
    expect(game.ply).toBe(17)
    expect(game.sans).toEqual(opera.moves.map(m => m.san))
    expect(game.headers.White).toBe(opera.headers.White)
    expect(game.headers.Date).toBeUndefined() // unknown values are left out
    expect(sharedPgn(game)).toContain('1. e4 e5 2. Nf3 d6')
  })

  it('ignores other hashes', () => {
    expect(readShareHash('#/g/abc/3')).toBeNull()
    expect(readShareHash('#/p/!!/3')).toBeNull()
  })
})
