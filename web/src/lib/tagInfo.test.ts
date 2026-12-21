import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

import { KNOWN_TAGS, tagInfo } from './tagInfo'

describe('tagInfo', () => {
  it('explains the tags in the review card', () => {
    for (const tag of ['creates-hole', 'center', 'tempo', 'line-end-threat']) {
      expect(tagInfo(tag)).toMatch(/\S{3}/)
    }
  })

  it('returns undefined for unknown tags, including Object.prototype names', () => {
    expect(tagInfo('made-up-tag')).toBeUndefined()
    expect(tagInfo('')).toBeUndefined()
    expect(tagInfo('constructor')).toBeUndefined()
    expect(tagInfo('toString')).toBeUndefined()
  })

  it('has a non-empty, distinct sentence for every tag', () => {
    const texts = KNOWN_TAGS.map(t => tagInfo(t) ?? '')
    expect(texts.every(t => t.length > 10)).toBe(true)
    expect(new Set(texts).size).toBe(texts.length)
  })

  it('covers every tag the engine can emit', () => {
    const src = readFileSync(new URL('../../../chess_explainer/explain.py', import.meta.url), 'utf8')
    const emitted = new Set<string>()
    for (const call of src.matchAll(/self\.tag\(([^)]*)\)/g)) {
      for (const m of call[1].matchAll(/"([a-z]+(?:-[a-z]+)*)"/g)) emitted.add(m[1])
    }
    expect(emitted.size).toBeGreaterThan(50)
    expect([...emitted].filter(t => !tagInfo(t))).toEqual([])
  })
})
