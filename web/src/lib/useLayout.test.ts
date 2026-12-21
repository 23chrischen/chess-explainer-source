import { describe, expect, it } from 'vitest'

import { layoutModeFor, parseLayout, prefersReducedMotion } from './useLayout'

describe('layoutModeFor', () => {
  it('uses the spec\'s breakpoints: 1344, 1024, 768', () => {
    expect(layoutModeFor(2560)).toBe('wide')
    expect(layoutModeFor(1344)).toBe('wide')
    expect(layoutModeFor(1343)).toBe('desktop')
    expect(layoutModeFor(1280)).toBe('desktop')
    expect(layoutModeFor(1024)).toBe('desktop')
    expect(layoutModeFor(1023)).toBe('tablet')
    expect(layoutModeFor(820)).toBe('tablet')
    expect(layoutModeFor(768)).toBe('tablet')
    expect(layoutModeFor(767)).toBe('mobile')
    expect(layoutModeFor(390)).toBe('mobile')
  })
})

describe('parseLayout', () => {
  it('reads the snapshot back: touch layouts are tablet and mobile', () => {
    expect(parseLayout('wide|0|0')).toEqual({ mode: 'wide', touchLayout: false, coarse: false, reducedMotion: false })
    expect(parseLayout('desktop|0|1')).toEqual({ mode: 'desktop', touchLayout: false, coarse: false, reducedMotion: true })
    expect(parseLayout('tablet|1|0')).toEqual({ mode: 'tablet', touchLayout: true, coarse: true, reducedMotion: false })
    expect(parseLayout('mobile|1|1')).toEqual({ mode: 'mobile', touchLayout: true, coarse: true, reducedMotion: true })
  })
})

describe('prefersReducedMotion', () => {
  it('is false where there is no window (server rendering, tests)', () => {
    expect(prefersReducedMotion()).toBe(false)
  })
})
