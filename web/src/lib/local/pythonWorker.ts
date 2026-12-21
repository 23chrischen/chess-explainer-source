// The explainer's Python, run by Pyodide in this module worker (browser mode). It analyses one request at a time with
// chess_explainer.browser.analyse(), whose searches block here on a SharedArrayBuffer until the page has answered them
// (Python can't await the page's promises). The messages are in protocol.ts.

import type { PyodideAPI } from 'pyodide'

import { WAITING, type ToPage, type ToPython } from './protocol'

const post = (message: ToPage) => (globalThis as unknown as { postMessage(m: ToPage): void }).postMessage(message)

let python: Promise<PyodideAPI> | null = null

async function load(base: string): Promise<PyodideAPI> {
  const { loadPyodide } = (await import(/* @vite-ignore */ `${base}pyodide/pyodide.mjs`)) as typeof import('pyodide')
  const [pyodide, sources] = await Promise.all([
    loadPyodide({ indexURL: `${base}pyodide/` }),
    fetch(`${base}python.json`).then(res => {
      if (!res.ok) throw new Error(`Could not load the explainer (${res.status}).`)
      return res.json() as Promise<{ files: Record<string, string> }>
    }),
  ])
  const root = '/explainer'
  for (const [name, text] of Object.entries(sources.files)) {
    const file = `${root}/${name}`
    pyodide.FS.mkdirTree(file.slice(0, file.lastIndexOf('/')))
    pyodide.FS.writeFile(file, text)
  }
  pyodide.runPython(`import sys; sys.path.insert(0, ${JSON.stringify(root)}); import chess_explainer.browser`)
  return pyodide
}

onmessage = async (event: MessageEvent<ToPython>) => {
  const { request, sab, base, workers, depth, maia } = event.data
  const flag = new Int32Array(sab, 0, 2)
  const data = new Uint8Array(sab, 8)
  const ask = (message: ToPage): string => {
    Atomics.store(flag, 0, WAITING)
    post(message)
    Atomics.wait(flag, 0, WAITING)
    // A copy: TextDecoder refuses views of shared memory.
    return new TextDecoder().decode(data.slice(0, flag[1]))
  }
  const hooks = {
    search: (job: string): string => ask({ type: 'search', job }),
    maia: (job: string): string => ask({ type: 'maia', job }),
    prefetch(job: string): void {
      post({ type: 'prefetch', job })
    },
    emit(event: string): void {
      post({ type: 'event', event })
    },
  }
  try {
    python ??= load(base)
    const pyodide = await python
    const analyse = pyodide.pyimport('chess_explainer.browser').analyse
    const refused = analyse(request, hooks, workers, depth, maia) as string | undefined
    analyse.destroy()
    post({ type: 'done', refused: refused ?? null })
  } catch (err) {
    post({ type: 'failed', message: err instanceof Error ? err.message : String(err) })
  }
}
