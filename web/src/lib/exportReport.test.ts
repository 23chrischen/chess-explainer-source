import { afterEach, describe, expect, it, vi } from 'vitest'

import type { GameReport } from '../types'
import { exportFilename, exportReport, slugify } from './exportReport'

describe('slugify', () => {
  it('lowercases, drops accents and joins words with hyphens', () => {
    expect(slugify('Paul Morphy')).toBe('paul-morphy')
    expect(slugify('Jörg Müller-Lyer')).toBe('jorg-muller-lyer')
    expect(slugify('  Duke Karl / Count Isouard  ')).toBe('duke-karl-count-isouard')
    expect(slugify('A.B. "Quick" O\'Neil')).toBe('a-b-quick-o-neil')
  })

  it('keeps the name short and never ends on a hyphen', () => {
    const long = slugify('x'.repeat(30) + ' ' + 'y'.repeat(30))
    expect(long.length).toBeLessThanOrEqual(40)
    expect(long.endsWith('-')).toBe(false)
  })

  it('is empty when there is nothing to keep', () => {
    expect(slugify('???')).toBe('')
    expect(slugify('日本')).toBe('')
  })
})

describe('exportFilename', () => {
  const now = new Date(2025, 9, 4, 12) // 4 Oct 2025, local

  it('is {white}-vs-{black}-{yyyy-mm-dd}.json with the game\'s date', () => {
    expect(exportFilename({ White: 'Paul Morphy', Black: 'Duke Karl / Count Isouard', Date: '1858.??.??' }, now)).toBe(
      'paul-morphy-vs-duke-karl-count-isouard-2025-10-04.json',
    )
    expect(exportFilename({ White: 'Adolf Anderssen', Black: 'Lionel Kieseritzky', Date: '1851.06.21' }, now)).toBe(
      'adolf-anderssen-vs-lionel-kieseritzky-1851-06-21.json',
    )
  })

  it('says white and black for unknown players, and uses today without a game date', () => {
    expect(exportFilename({ White: '?', Black: '?', Date: '2023.01.05' }, now)).toBe('white-vs-black-2023-01-05.json')
    expect(exportFilename({}, now)).toBe('white-vs-black-2025-10-04.json')
    expect(exportFilename({ White: '日本', Black: 'B', Date: '????.??.??' }, now)).toBe('white-vs-b-2025-10-04.json')
  })

  it('falls back to the UTC date header', () => {
    expect(exportFilename({ White: 'A', Black: 'B', UTCDate: '2022.12.31' }, now)).toBe('a-vs-b-2022-12-31.json')
  })

  it('ignores an impossible date', () => {
    expect(exportFilename({ White: 'A', Black: 'B', Date: '2022.13.40' }, now)).toBe('a-vs-b-2025-10-04.json')
  })
})

describe('exportReport', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('does nothing without a report', () => {
    expect(exportReport(null)).toBe(false)
  })

  it('downloads the report as JSON under the filename', async () => {
    const link = { href: '', download: '', hidden: false, click: vi.fn(), remove: vi.fn() }
    const blobs: Blob[] = []
    vi.stubGlobal('document', { createElement: vi.fn(() => link), body: { append: vi.fn() } })
    vi.stubGlobal('window', { setTimeout: vi.fn() })
    vi.stubGlobal('URL', { createObjectURL: vi.fn((b: Blob) => (blobs.push(b), 'blob:report')), revokeObjectURL: vi.fn() })
    const report = { headers: { White: 'A', Black: 'B', Date: '2023.01.05' }, moves: [], white: {}, black: {} } as unknown as GameReport
    expect(exportReport(report)).toBe(true)
    expect(link).toMatchObject({ href: 'blob:report', download: 'a-vs-b-2023-01-05.json' })
    expect(link.click).toHaveBeenCalledOnce()
    expect(link.remove).toHaveBeenCalledOnce()
    expect(blobs[0].type).toBe('application/json')
    expect(JSON.parse(await blobs[0].text())).toEqual(report)
  })
})
