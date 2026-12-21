import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

const css = readFileSync(new URL('./index.css', import.meta.url), 'utf8')

describe('pointer cursor', () => {
  it('gives buttons the hand cursor at the base layer (Tailwind preflight resets it)', () => {
    expect(css).toMatch(/button,\s*\[role='button'\][^{]*\{\s*cursor: pointer;/)
  })
  it('keeps disabled controls off the hand', () => {
    expect(css).toMatch(/:disabled[^{]*\{\s*cursor: default;/)
  })
})
