import { describe, expect, it } from 'vitest'

import { countGames, gameLabel, splitGames } from './pgn'

const OPERA = `[Event "Paris Opera"]
[Site "Paris FRA"]
[Date "1858.??.??"]
[Round "?"]
[White "Paul Morphy"]
[Black "Duke Karl / Count Isouard"]
[Result "1-0"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 1-0`

const IMMORTAL = `[Event "London casual game"]
[Site "London ENG"]
[Date "1851.06.21"]
[Round "?"]
[White "Adolf Anderssen"]
[Black "Lionel Kieseritzky"]
[Result "1-0"]

1. e4 e5 2. f4 exf4 1-0`

describe('splitGames', () => {
  it('finds nothing in empty text', () => {
    expect(splitGames('')).toEqual([])
    expect(splitGames('  \n\n ')).toEqual([])
    expect(countGames('just some words')).toBe(0)
  })

  it('counts one game per [Event tag', () => {
    expect(countGames(OPERA)).toBe(1)
    expect(countGames(`${OPERA}\n\n${IMMORTAL}`)).toBe(2)
    expect(countGames(`${OPERA}\n\n\n${IMMORTAL}\n\n${OPERA}\n`)).toBe(3)
    expect(countGames(`  [Event "Indented"]\n\n1. e4 e5`)).toBe(1)
  })

  it('numbers games from 1 and keeps each one\'s own text and headers', () => {
    const games = splitGames(`${OPERA}\n\n${IMMORTAL}`)
    expect(games.map(g => g.index)).toEqual([1, 2])
    expect(games[0].text).toBe(OPERA)
    expect(games[1].text).toBe(IMMORTAL)
    expect(games[0].headers.White).toBe('Paul Morphy')
    expect(games[1].headers).toMatchObject({ White: 'Adolf Anderssen', Date: '1851.06.21' })
  })

  it('treats a text with moves but no tags as one game', () => {
    const games = splitGames('1. e4 e5 2. Nf3 Nc6 3. Bb5 a6')
    expect(games).toHaveLength(1)
    expect(games[0].headers).toEqual({})
    expect(games[0].text).toBe('1. e4 e5 2. Nf3 Nc6 3. Bb5 a6')
  })

  it('handles Windows line endings and a byte-order mark', () => {
    const text = `﻿${OPERA}\n\n${IMMORTAL}`.replace(/\n/g, '\r\n')
    const games = splitGames(text)
    expect(games).toHaveLength(2)
    expect(games[0].headers.Event).toBe('Paris Opera')
  })

  it('keeps tags that do not come first with their game', () => {
    const sorted = `[Black "B"]\n[Event "One"]\n[White "W"]\n\n1. e4 e5 1/2-1/2\n\n[Black "D"]\n[Event "Two"]\n[White "C"]\n\n1. d4 d5 1/2-1/2`
    expect(countGames(sorted)).toBe(2)
  })

  it('reads escaped quotes in a header', () => {
    const [game] = splitGames('[Event "The \\"Big\\" one"]\n[White "A"]\n\n1. e4 e5')
    expect(game.headers.Event).toBe('The "Big" one')
  })

  it('does not take tag-like text inside the moves for a new game', () => {
    const text = `${OPERA.replace('1. e4', '1. e4 { [%clk 0:03:00] }')}\n`
    expect(countGames(text)).toBe(1)
  })

  it('counts movetext that comes before the first tags as its own game', () => {
    expect(countGames(`1. e4 e5 1-0\n\n${OPERA}`)).toBe(2)
  })
})

describe('gameLabel', () => {
  const [opera, immortal] = splitGames(`${OPERA}\n\n${IMMORTAL}`)

  it('writes "{i}. {White} – {Black} · {Event} {Year}"', () => {
    expect(gameLabel(opera)).toBe('1. Paul Morphy – Duke Karl / Count Isouard · Paris Opera 1858')
    expect(gameLabel(immortal)).toBe('2. Adolf Anderssen – Lionel Kieseritzky · London casual game 1851')
  })

  it('falls back to the site, and drops what is missing', () => {
    const [game] = splitGames('[Event "?"]\n[Site "Lichess"]\n[Date "????.??.??"]\n[White "?"]\n[Black "Bo"]\n\n1. e4')
    expect(gameLabel(game)).toBe('1. White – Bo · Lichess')
    const [bare] = splitGames('1. e4 e5')
    expect(gameLabel(bare)).toBe('1. White – Black')
    const [yearOnly] = splitGames('[Event "?"]\n[Site "?"]\n[Date "2023.01.05"]\n\n1. e4')
    expect(gameLabel(yearOnly)).toBe('1. White – Black · 2023')
  })
})
