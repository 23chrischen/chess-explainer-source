// What a browser-mode build (VITE_ANALYSIS=browser) adds beside the app, under browser/:
//
//   pyodide/   Python compiled to WebAssembly (the npm `pyodide` package, copied)
//   engine/    Stockfish 19 Lite, single-threaded WebAssembly (GPL-3), downloaded and checked against pinned hashes
//   maia/      Maia-3 (AGPL-3): our ONNX export of its 5M network (maia3/, made by tools/maia3_onnx.py) and ONNX
//              Runtime Web (the npm `onnxruntime-web` package's WebAssembly build, copied)
//   python.json  the explainer's Python source (../chess_explainer) and python-chess's, as {path: text}
//
// `npm run dev` serves the same files from memory, rebuilding python.json on each load so Python edits show up on
// reload. A server-mode build (the default, and the Dockerfile's) uses none of this.

import { createHash } from 'node:crypto'
import { existsSync } from 'node:fs'
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { gunzipSync } from 'node:zlib'
import type { Plugin } from 'vite'

const WEB = path.dirname(fileURLToPath(import.meta.url))
const PACKAGE = path.join(WEB, '..', 'chess_explainer')
const CACHE = path.join(WEB, 'node_modules', '.cache', 'browser-assets')
const PYODIDE = path.join(WEB, 'node_modules', 'pyodide')
const PYODIDE_FILES = ['pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json']
const ORT = path.join(WEB, 'node_modules', 'onnxruntime-web', 'dist')
const ORT_FILES = ['ort.wasm.bundle.min.mjs', 'ort-wasm-simd-threaded.wasm']
// Maia-3 5M (HF UofTCSSLab/Maia3-5M rev b6559de2) as ONNX with fp16 weights: 10.8 MB, within 0.0011 of PyTorch's
// probabilities on 423 positions x 21 ratings. Rebuild with tools/maia3_onnx.py and update the hash.
const MAIA3_MODEL = { file: path.join(WEB, 'maia3', 'maia3-5m.onnx'), sha256: 'd775aca8077fd8ddcda0eab60ffaeb5a48f3b3bdad945461e23b334421a3c0a2' }

interface Download {
  name: string
  urls: string[]
  sha256: string
}

const STOCKFISH: Download[] = ['js', 'wasm'].map(ext => ({
  name: `stockfish-19-lite-single.${ext}`,
  urls: ['cdn.jsdelivr.net/npm', 'unpkg.com'].map(host => `https://${host}/stockfish@19.0.0/bin/stockfish-19-lite-single.${ext}`),
  sha256:
    ext === 'js'
      ? 'd3344124ab067fb0b90ee77873bb8e9fbf5fc01bc525fe714b0f942581e889e6'
      : '57ac2d72312aba346760e3f173f687a8c211208e97a87268436f7f0e10bb5387',
}))

// python-chess publishes only a source archive; its package is pure Python, so the archive's chess/ is all we need.
// Keep the version in step with what pyproject.toml allows.
const PYTHON_CHESS: Download = {
  name: 'chess-1.11.2.tar.gz',
  urls: ['https://files.pythonhosted.org/packages/93/09/7d04d7581ae3bb8b598017941781bceb7959dd1b13e3ebf7b6a2cd843bc9/chess-1.11.2.tar.gz'],
  sha256: 'a8b43e5678fdb3000695bdaa573117ad683761e5ca38e591c4826eba6d25bb39',
}

const sha256 = (data: Uint8Array) => createHash('sha256').update(data).digest('hex')

/** A pinned file, from the cache or downloaded (and cached); refused if its hash is not the pinned one. */
async function download(file: Download): Promise<Buffer> {
  const cached = path.join(CACHE, file.name)
  if (existsSync(cached)) {
    const data = await readFile(cached)
    if (sha256(data) === file.sha256) return data
  }
  const errors: string[] = []
  for (const url of file.urls) {
    try {
      const res = await fetch(url)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = Buffer.from(await res.arrayBuffer())
      if (sha256(data) !== file.sha256) throw new Error('its SHA-256 is not the pinned one')
      await mkdir(CACHE, { recursive: true })
      await writeFile(cached, data)
      return data
    } catch (err) {
      errors.push(`${url}: ${err instanceof Error ? err.message : String(err)}`)
    }
  }
  throw new Error(`Could not download ${file.name}:\n  ${errors.join('\n  ')}`)
}

/** The regular files of a .tar.gz, by path (enough of the format for a Python source archive). */
export function untar(gz: Uint8Array): Map<string, Buffer> {
  const tar = gunzipSync(gz)
  const files = new Map<string, Buffer>()
  const text = (from: number, length: number) => tar.toString('utf8', from, from + length).replace(/\0.*$/s, '')
  let longName: string | null = null
  for (let at = 0; at + 512 <= tar.length; ) {
    const name = text(at, 100)
    if (!name) break
    const size = parseInt(text(at + 124, 12).trim() || '0', 8)
    const type = text(at + 156, 1) || '0'
    const prefix = text(at + 345, 155)
    const body = tar.subarray(at + 512, at + 512 + size)
    if (type === 'x') {
      longName = /\d+ path=(.*)\n/.exec(body.toString('utf8'))?.[1] ?? null // a pax header: the next file's long name
    } else {
      if (type === '0') files.set(longName ?? (prefix ? `${prefix}/${name}` : name), Buffer.from(body))
      longName = null
    }
    at += 512 + Math.ceil(size / 512) * 512
  }
  return files
}

/** python.json: the explainer's package and python-chess's, as the Python worker writes them to its file system. */
export async function pythonSources(): Promise<string> {
  const files: Record<string, string> = {}
  for (const name of (await readdir(PACKAGE)).sort()) {
    if (name.endsWith('.py')) files[`chess_explainer/${name}`] = await readFile(path.join(PACKAGE, name), 'utf8')
  }
  for (const name of (await readdir(path.join(PACKAGE, 'data'))).sort()) {
    files[`chess_explainer/data/${name}`] = await readFile(path.join(PACKAGE, 'data', name), 'utf8')
  }
  for (const [name, data] of untar(await download(PYTHON_CHESS))) {
    const inner = /^chess-[^/]+\/(chess\/.+)$/.exec(name)?.[1]
    if (inner) files[inner] = data.toString('utf8')
  }
  return JSON.stringify({ files })
}

/** The AGPL-3 code the page runs Maia-3 with, as one text file the footer links (the server offers
 * maia3_bridge.py the same way): the network's web worker and the script that exported the network. */
export async function maiaSource(): Promise<string> {
  const files = ['web/src/lib/local/maia3/encode.ts', 'web/src/lib/local/maia3/protocol.ts',
    'web/src/lib/local/maia3/maiaWorker.ts', 'web/src/lib/local/maia3/client.ts', 'tools/maia3_onnx.py']
  const parts = [
    'Maia-3 in Chess Explainer: the source of the code that runs it in your browser (AGPL-3.0-or-later).',
    'Maia-3 itself: https://github.com/CSSLab/maia3 . Network: its published 5M weights, exported by tools/maia3_onnx.py.',
    'Runtime: ONNX Runtime Web (MIT), https://github.com/microsoft/onnxruntime .',
  ]
  for (const name of files) parts.push(`\n===== ${name} =====\n\n${await readFile(path.join(WEB, '..', name), 'utf8')}`)
  return parts.join('\n')
}

/** Every file under browser/, by its path there. */
async function assets(): Promise<Map<string, Buffer | string>> {
  const out = new Map<string, Buffer | string>()
  for (const name of PYODIDE_FILES) out.set(`pyodide/${name}`, await readFile(path.join(PYODIDE, name)))
  for (const file of STOCKFISH) out.set(`engine/${file.name}`, await download(file))
  for (const name of ORT_FILES) out.set(`maia/${name}`, await readFile(path.join(ORT, name)))
  const model = await readFile(MAIA3_MODEL.file)
  if (sha256(model) !== MAIA3_MODEL.sha256) throw new Error(`${MAIA3_MODEL.file}: its SHA-256 is not the pinned one`)
  out.set('maia/maia3-5m.onnx', model)
  out.set('maia/source.txt', await maiaSource())
  out.set('python.json', await pythonSources())
  return out
}

const TYPES: Record<string, string> = {
  '.mjs': 'text/javascript',
  '.js': 'text/javascript',
  '.wasm': 'application/wasm',
  '.json': 'application/json',
  '.zip': 'application/zip',
  '.onnx': 'application/octet-stream',
  '.txt': 'text/plain; charset=utf-8',
}

/** Pages that analyse in the browser block a worker on a SharedArrayBuffer, which needs cross-origin isolation. */
export const ISOLATION_HEADERS = {
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Cross-Origin-Embedder-Policy': 'require-corp',
}

// Every page and worker needs cross-origin isolation; Vite's hashed bundles never change, so they can be kept a year.
const STATIC_HEADERS = `/*
${Object.entries(ISOLATION_HEADERS)
  .map(([name, value]) => `  ${name}: ${value}`)
  .join('\n')}

/assets/*
  Cache-Control: public, max-age=31536000, immutable
`

export function browserAssets(): Plugin {
  let outDir = ''
  let files: Promise<Map<string, Buffer | string>> | null = null
  return {
    name: 'chess-explainer-browser-assets',
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir)
    },
    configureServer(server) {
      server.middlewares.use('/browser/', (req, res, next) => {
        const name = decodeURIComponent((req.url ?? '').split('?')[0]).replace(/^\//, '')
        void (async () => {
          files ??= assets()
          const all = await files
          const data = name === 'python.json' ? await pythonSources() : all.get(name)
          if (data === undefined) return next()
          res.setHeader('Content-Type', TYPES[path.extname(name)] ?? 'application/octet-stream')
          res.setHeader('Cache-Control', 'no-cache')
          // Not added by server.headers to a middleware's answers, and a worker script without them is blocked.
          for (const [name, value] of Object.entries(ISOLATION_HEADERS)) res.setHeader(name, value)
          res.end(data)
        })().catch(next)
      })
    },
    async writeBundle() {
      for (const [name, data] of await assets()) {
        const target = path.join(outDir, 'browser', name)
        await mkdir(path.dirname(target), { recursive: true })
        await writeFile(target, data)
      }
      // For a static host that reads Netlify-style _headers (Cloudflare Workers/Pages, Netlify); see wrangler.jsonc.
      await writeFile(path.join(outDir, '_headers'), STATIC_HEADERS)
    },
  }
}
