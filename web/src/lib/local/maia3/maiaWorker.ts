// SPDX-License-Identifier: AGPL-3.0-or-later
// Maia-3 in the browser: a module worker that runs the network with ONNX Runtime Web and answers what
// chess_explainer/maia3_bridge.py answers on the server (the legal moves' probabilities, for a batch of ratings).
// The network is our ONNX export of the published Maia-3 5M weights (tools/maia3_onnx.py): fp16 weights, fp32 maths.
// Maia-3 is AGPL-3, so this file is too.

import type * as Ort from 'onnxruntime-web'

import { DIM, encode, legalProbabilities } from './encode'
import type { MaiaQuery, MaiaReply, ToMaia } from './protocol'

const post = (message: MaiaReply) => (globalThis as unknown as { postMessage(m: MaiaReply): void }).postMessage(message)

let session: Promise<{ ort: typeof Ort; session: Ort.InferenceSession }> | null = null

async function load(base: string) {
  const ort = (await import(/* @vite-ignore */ `${base}maia/ort.wasm.bundle.min.mjs`)) as typeof Ort
  ort.env.wasm.numThreads = 1 // beside four Stockfish workers; more threads only took cores from them
  ort.env.wasm.wasmPaths = { wasm: `${base}maia/ort-wasm-simd-threaded.wasm` }
  const res = await fetch(`${base}maia/maia3-5m.onnx`)
  if (!res.ok) throw new Error(`Could not load Maia-3 (${res.status}).`)
  const model = new Uint8Array(await res.arrayBuffer())
  return { ort, session: await ort.InferenceSession.create(model, { executionProviders: ['wasm'] }) }
}

async function run(query: MaiaQuery): Promise<{ moves: string[]; p: number[][] }> {
  const { ort, session: s } = await session!
  const n = query.self.length
  if (!query.moves.length || !n) return { moves: query.moves, p: query.self.map(() => []) }
  const one = encode(query.fens)
  const tokens = new Float32Array(n * one.length)
  for (let i = 0; i < n; i++) tokens.set(one, i * one.length)
  const out = await s.run({
    tokens: new ort.Tensor('float32', tokens, [n, 64, DIM]),
    elo_self: new ort.Tensor('int64', BigInt64Array.from(query.self, e => BigInt(Math.round(e))), [n]),
    elo_oppo: new ort.Tensor('int64', new BigInt64Array(n).fill(BigInt(Math.round(query.oppo))), [n]),
  })
  const logits = out.logits_move.data as Float32Array
  const black = query.fens[query.fens.length - 1].split(' ')[1] === 'b'
  return { moves: query.moves, p: legalProbabilities(logits, n, query.moves, black) }
}

onmessage = (event: MessageEvent<ToMaia>) => {
  const message = event.data
  const error = (err: unknown) => (err instanceof Error ? err.message : String(err))
  if (message.type === 'load') {
    session ??= load(message.base)
    session.then(
      () => post({ type: 'ready' }),
      err => post({ type: 'failed', message: error(err) }),
    )
  } else {
    if (!session) return post({ type: 'answer', id: message.id, error: 'Maia-3 was not loaded.' })
    run(message).then(
      answer => post({ type: 'answer', id: message.id, ...answer }),
      err => post({ type: 'answer', id: message.id, error: error(err) }),
    )
  }
}
