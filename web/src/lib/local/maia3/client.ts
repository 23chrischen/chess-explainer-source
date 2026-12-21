// SPDX-License-Identifier: AGPL-3.0-or-later
// The page's side of the Maia-3 worker (maiaWorker.ts): load the network once, then answer Python's questions.

import type { MaiaQuery, MaiaReply, ToMaia } from './protocol'

export interface MaiaAnswer {
  moves: string[]
  p: number[][]
}

export class MaiaClient {
  private worker: Worker
  private loaded: Promise<void>
  private pending = new Map<number, { resolve(a: MaiaAnswer): void; reject(e: Error): void }>()
  private next = 1

  constructor(base: string, make: () => Worker = () => new Worker(new URL('./maiaWorker.ts', import.meta.url), { type: 'module' })) {
    this.worker = make()
    let ready: () => void = () => {}
    let failed: (e: Error) => void = () => {}
    this.loaded = new Promise((resolve, reject) => {
      ready = resolve
      failed = reject
    })
    this.loaded.catch(() => {}) // reported when asked for
    this.worker.onmessage = (event: MessageEvent<MaiaReply>) => {
      const m = event.data
      if (m.type === 'ready') ready()
      else if (m.type === 'failed') failed(new Error(m.message))
      else {
        const waiting = this.pending.get(m.id)
        this.pending.delete(m.id)
        if (!waiting) return
        if (m.error !== undefined || !m.moves || !m.p) waiting.reject(new Error(m.error ?? 'no answer'))
        else waiting.resolve({ moves: m.moves, p: m.p })
      }
    }
    this.worker.onerror = event => {
      event.preventDefault()
      const err = new Error(event.message || 'the Maia-3 worker stopped')
      failed(err)
      for (const waiting of this.pending.values()) waiting.reject(err)
      this.pending.clear()
    }
    this.post({ type: 'load', base })
  }

  /** Resolves once the network is loaded; rejects when it can't be. */
  ready(): Promise<void> {
    return this.loaded
  }

  async query(query: MaiaQuery): Promise<MaiaAnswer> {
    await this.loaded
    const id = this.next++
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject })
      this.post({ type: 'query', id, ...query })
    })
  }

  terminate(): void {
    this.worker.terminate()
    for (const waiting of this.pending.values()) waiting.reject(new Error('stopped'))
    this.pending.clear()
  }

  private post(message: ToMaia): void {
    this.worker.postMessage(message)
  }
}
